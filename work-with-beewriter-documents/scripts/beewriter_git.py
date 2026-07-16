#!/usr/bin/env python3
"""Resolve BeeWriter URLs and persist Git credentials without exposing tokens."""

from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote, urlparse


DEFAULT_HOST = "beewriter.opendev.space"
USERNAME = "git"


class BeeWriterError(RuntimeError):
    pass


def git(
    args: list[str],
    *,
    input_text: str | None = None,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        input=input_text,
        text=True,
        capture_output=True,
        check=check,
        env=env,
    )


def resolve_url(value: str) -> dict[str, str | None]:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise BeeWriterError("Expected an absolute BeeWriter HTTP(S) URL.")

    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if len(parts) >= 5 and parts[:3] == ["api", "git-remote", "git"]:
        org_id = parts[3]
        repo_name = parts[4]
        if not repo_name.endswith(".git"):
            raise BeeWriterError("BeeWriter Clone URLs must end in .git.")
        project = repo_name[:-4]
        if not org_id or not project:
            raise BeeWriterError("Clone URL is missing an organization or project.")
        return {
            "clone_url": f"{parsed.scheme}://{parsed.netloc}/api/git-remote/git/{org_id}/{project}.git",
            "document_path": None,
            "host": parsed.hostname,
            "org_id": org_id,
            "project": project,
        }

    if len(parts) >= 4 and parts[0] == "w":
        org_id = parts[1]
        project = parts[2]
        document_path = "/".join(parts[3:])
        if not document_path.endswith((".qmd", ".md")):
            raise BeeWriterError("BeeWriter document URL must end in .qmd or .md.")
        return {
            "clone_url": f"{parsed.scheme}://{parsed.netloc}/api/git-remote/git/{org_id}/{project}.git",
            "document_path": document_path,
            "host": parsed.hostname,
            "org_id": org_id,
            "project": project,
        }

    raise BeeWriterError(
        "Expected /w/<org>/<project>/<document> or "
        "/api/git-remote/git/<org>/<project>.git."
    )


def ensure_persistent_helper(host: str) -> str:
    credential_dir = Path.home() / ".config" / "beewriter"
    credential_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    credential_dir.chmod(0o700)
    credential_file = credential_dir / "git-credentials"
    credential_file.touch(mode=0o600, exist_ok=True)
    credential_file.chmod(0o600)
    scoped_key = f"credential.https://{host}.helper"
    helper_value = f"store --file={credential_file}"
    # An empty helper entry resets inherited helpers for this URL. This keeps
    # BeeWriter independent of macOS Keychain and other interactive helpers.
    git(["config", "--global", "--replace-all", scoped_key, ""])
    git(["config", "--global", "--add", scoped_key, helper_value])
    return helper_value


def credential_input(host: str, token: str | None = None) -> str:
    fields = ["protocol=https", f"host={host}", f"username={USERNAME}"]
    if token is not None:
        fields.append(f"password={token}")
    return "\n".join(fields) + "\n\n"


def parse_credential(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in output.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key] = value
    return values


def setup_token(clone_url: str | None) -> None:
    resolved = resolve_url(clone_url) if clone_url else None
    host = str(resolved["host"] if resolved else DEFAULT_HOST)
    if not host:
        raise BeeWriterError("Could not determine the BeeWriter hostname.")

    helper = ensure_persistent_helper(host)
    git(["config", "--global", f"credential.https://{host}.username", USERNAME])

    token = getpass.getpass(f"BeeWriter access token for {host}: ").strip()
    if not token:
        raise BeeWriterError("Token cannot be empty.")
    if not token.startswith("bwgt_"):
        raise BeeWriterError("BeeWriter Git access tokens must start with bwgt_.")

    git(["credential", "reject"], input_text=credential_input(host))
    git(["credential", "approve"], input_text=credential_input(host, token))

    no_prompt_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    filled = git(
        ["credential", "fill"],
        input_text=credential_input(host),
        check=False,
        env=no_prompt_env,
    )
    values = parse_credential(filled.stdout)
    if filled.returncode != 0 or values.get("username") != USERNAME or values.get("password") != token:
        raise BeeWriterError("Git could not retrieve the saved BeeWriter credential in a fresh process.")

    if resolved:
        checked = git(
            ["ls-remote", "--heads", str(resolved["clone_url"]), "main"],
            check=False,
            env=no_prompt_env,
        )
        if checked.returncode != 0:
            raise BeeWriterError(checked.stderr.strip() or "Saved token was rejected by the Clone URL.")

    del token
    print(f"Saved BeeWriter credential globally in: {helper.removeprefix('store --file=')}")
    if resolved:
        print("Verified authenticated access to the BeeWriter project.")


def check_access(clone_url: str) -> None:
    resolved = resolve_url(clone_url)
    no_prompt_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    checked = git(
        ["ls-remote", "--heads", str(resolved["clone_url"]), "main"],
        check=False,
        env=no_prompt_env,
    )
    if checked.returncode != 0:
        raise BeeWriterError(checked.stderr.strip() or "BeeWriter credential check failed.")
    print("BeeWriter Git credential is available and the project is accessible.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    resolve_parser = subparsers.add_parser("resolve", help="Resolve a document or Clone URL.")
    resolve_parser.add_argument("url")

    setup_parser = subparsers.add_parser("setup", help="Prompt for and persist a BeeWriter token.")
    setup_parser.add_argument("clone_url", nargs="?")

    check_parser = subparsers.add_parser("check", help="Verify saved credentials without prompting.")
    check_parser.add_argument("clone_url")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "resolve":
            print(json.dumps(resolve_url(args.url), indent=2, sort_keys=True))
        elif args.command == "setup":
            setup_token(args.clone_url)
        elif args.command == "check":
            check_access(args.clone_url)
        return 0
    except (BeeWriterError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            message = error.stderr.strip() or str(error)
        else:
            message = str(error)
        print(f"Error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
