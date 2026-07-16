---
name: work-with-beewriter-documents
description: Read, inspect, edit, create, rename, or delete BeeWriter Quarto and Markdown documents through BeeWriter's authenticated Git smart-HTTP remote. Use when a user provides a BeeWriter document URL, project URL, or Clone URL and asks to read a document, change document content or project files, publish an edit back to BeeWriter, or configure reusable BeeWriter Git-token access.
---

# Work with BeeWriter documents

Use BeeWriter's Git remote as the external read/write surface. Clone and fetch read the persisted project snapshot; every accepted push is imported into the live collaborative project before remote `main` is updated.

## Required inputs

Obtain one of:

- A document URL: `https://<host>/w/<org-id>/<project>/<path.qmd>`
- A Clone URL: `https://<host>/api/git-remote/git/<org-id>/<project>.git`
- A project page from which the Git panel's Clone URL can be copied

For a document URL, the first path segment after the organization is the project. Derive the Clone URL and repository-relative document path with:

```bash
python3 <skill-dir>/scripts/beewriter_git.py resolve '<document-or-clone-url>'
```

If only a project page is available, open Project settings, select Git, and copy the displayed Clone URL. Do not guess a project slug from its display title.

## Configure the token once

Before the first Git operation, check for stateless credential access:

```bash
python3 <skill-dir>/scripts/beewriter_git.py check '<clone-url>'
```

If the check fails, guide the user to create or copy a personal access token at `https://<host>/account/tokens`, then run:

```bash
python3 <skill-dir>/scripts/beewriter_git.py setup '<clone-url>'
```

The setup command prompts without echoing, fixes the username as `git`, and saves the token in one global file at `~/.config/beewriter/git-credentials` with file mode `600`. Git is configured to use that file only for the BeeWriter host, so fresh agent runs can authenticate without Keychain prompts. The command verifies retrieval from a fresh process and optionally verifies the Clone URL. One token works across every BeeWriter project the user can edit.

Never place the token in this skill, a repository, a remote URL, a command-line argument, or an environment file. Let Git retrieve it from the configured global credential file.

## Read a document

For a new checkout:

```bash
git clone '<clone-url>' '<workdir>'
git -C '<workdir>' status --short --branch
```

For an existing clean checkout:

```bash
git -C '<workdir>' switch main
git -C '<workdir>' pull --ff-only origin main
```

Then read the repository-relative path returned by `resolve`. Search the whole project when the task depends on cross-references, `_quarto.yml`, includes, bibliography files, or assets. Prefer `rg` and direct file reads.

Clones may contain `*.comments.json` and `*.chat.json`. They are readable projections only. Do not edit or push them. Binary `*.ystate` files are canonical server plumbing and are intentionally absent or ignored.

## Write a document

1. Start clean and current.

```bash
git -C '<workdir>' switch main
git -C '<workdir>' pull --ff-only origin main
git -C '<workdir>' status --short
```

Stop if unrelated local changes exist. Do not overwrite them.

2. Edit the smallest relevant set of regular files. Preserve Quarto syntax, YAML frontmatter, authored HTML comments, code fences, and surrounding formatting. Read referenced project files before changing cross-document structure.

3. Review and validate.

```bash
git -C '<workdir>' diff --check
git -C '<workdir>' diff -- '<path>'
git -C '<workdir>' status --short
```

Run any project-specific validation the user or repository requires. At minimum, confirm touched `.qmd`/`.md` frontmatter is valid YAML.

4. Commit only intended files.

```bash
git -C '<workdir>' add -- '<path>'
git -C '<workdir>' commit -m '<concise description>'
```

5. Reconcile with the latest remote state, then push directly to `main`.

```bash
git -C '<workdir>' pull --rebase origin main
git -C '<workdir>' push origin main
PUSHED_COMMIT=$(git -C '<workdir>' rev-parse HEAD)
<skill-dir>/scripts/wait-for-import.sh '<workdir>' "$PUSHED_COMMIT"
git -C '<workdir>' pull --ff-only origin main
```

The HTTP push completing only means the push was accepted. Do not report the BeeWriter write as complete until `wait-for-import.sh` confirms the pushed commit is an ancestor of remote `main`, then re-read the affected file from `origin/main` or the refreshed checkout.

## Creating, renaming, and deleting documents

- Create new BeeWriter documents as `.qmd` unless the existing project deliberately uses `.md`.
- Use `git mv` for renames and `git rm` for deletions.
- If the push does not edit `_quarto.yml` or `_quarto.yaml`, BeeWriter reconciles added, renamed, and deleted documents into project structure automatically.
- If the push edits a Quarto config, the pushed config is authoritative. Update it intentionally and validate its referenced paths.
- Deleting or renaming a document that is actively open in collaboration may be protected: BeeWriter keeps the live path and creates a conflict comment instead.

## Branch and conflict semantics

- A direct push to `main` is the normal path. BeeWriter temporarily reroutes it to a synthetic candidate and imports it safely.
- Any pushed feature branch is also imported automatically; it is not a conventional review-only branch. A successful imported branch is pruned from the remote.
- Force-pushes and remote branch deletion are rejected. Always fast-forward or rebase locally.
- Markdown/Quarto text conflicts keep the current live text and surface incoming hunks as BeeWriter comments.
- Non-document merge conflicts fail the import without changing live files. Refresh from `main`, resolve locally, and push a new fast-forward commit.
- If import verification times out, do not claim success. Inspect the retained branch refs and BeeWriter import state, refresh `main`, and resolve the reported conflict.

## Forbidden push content

Do not add or modify:

- `*.ystate`, derived `*.ystate.*`, `*.comments.ystate`, or `*.chat.ystate`
- `*.conversion-seeds.json`, `*.bak`, or BeeWriter atomic-write temp files
- `*.comments.json` or `*.chat.json`
- symlinks, submodules, or other non-regular file entries
- reserved internal paths such as `.git`, `.beewriter`, or `.remotes`

Read [references/git-integration.md](references/git-integration.md) when diagnosing authentication, rejected pushes, delayed imports, conflict comments, active-document behavior, or Quarto-structure reconciliation.
