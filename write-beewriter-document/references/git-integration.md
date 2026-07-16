# BeeWriter Git integration reference

Use this reference to explain behavior or diagnose failures. The workflow in `SKILL.md` remains the operational source.

## Request and authentication path

1. Git talks smart HTTP at `/api/git-remote/git/<orgId>/<project>.git`.
2. HTTP Basic authentication uses any username and the BeeWriter personal access token as the password; the product-facing convention is username `git`.
3. The token resolves to a BeeWriter user. It is user-scoped, not organization-scoped.
4. Each request resolves that user against the organization in the URL. Only `owner` and `editor` roles can clone or push.
5. Before serving Git, BeeWriter initializes or refreshes the project's live Git repository and mirrors its `main` into the bare smart-HTTP repository.

Relevant BeeWriter source: `apps/writer-server/src/routes/git-remote.ts`, `apps/writer-server/src/git/git-remote-service.ts`, and `apps/writer-server/src/server.ts`.

## Clone and fetch behavior

Every smart-HTTP request calls the remote-provisioning path. It:

- requires an existing project directory;
- initializes the live project repository when needed;
- refreshes the managed `.gitignore`;
- removes tracked canonical Yjs sidecars from Git while leaving them on disk;
- commits a synchronized project baseline when the persisted worktree changed;
- fetches live `main` into the bare remote;
- replays pending accepted push events.

Therefore a clone or fetch reads the latest persisted project projection synchronized into Git at request time. The `.qmd` and `.md` files are the human-readable document projections.

## Push acceptance rules

The bare repository's pre-receive hook checks every updated branch:

- only `refs/heads/*` branch refs are accepted;
- branch deletion is rejected;
- non-fast-forward updates are rejected;
- every changed path must pass BeeWriter project-path validation;
- every pushed entry must be a regular blob (`100644` or `100755`);
- managed sidecars and read-only comment/chat projections are rejected.

Submodules, symlinks, force-pushes, and forbidden internal paths cannot enter a BeeWriter project through Git.

Relevant source: `apps/writer-server/src/git/git-hook-runner.ts`, `apps/writer-server/src/git/git-remote-shared.ts`, and `apps/writer-server/src/project-gitignore.ts`.

## Direct `main` pushes

A fast-forward push to `main` is intentionally accepted, but the raw pushed commit is not left as live `main`:

1. The post-receive hook stores the pushed commit at `refs/heads/bw-import/<commit>`.
2. It rolls bare `main` back to the pre-push commit.
3. It records a push event with the user's identity and token id.
4. After the HTTP Git process completes, the server asynchronously imports the candidate.
5. On success, the live project's reconciled `main` is mirrored back to the bare remote and the candidate ref is pruned.
6. On failure, live `main` stays unchanged and the candidate remains retryable.

This is why a successful `git push` must be followed by remote-`main` verification.

Feature branches enter the same import path automatically. They are candidates, not durable review branches.

## Import into collaborative state

For each candidate, BeeWriter:

1. Captures canonical snapshots and state vectors for active documents.
2. Creates a temporary worktree at live `main`.
3. Seeds changed documents from canonical Yjs state, including inactive documents whose on-disk `.qmd` projection is stale.
4. Merges the candidate with `--no-ff`.
5. Resolves supported Markdown/Quarto conflicts into document content plus conflict-comment drafts.
6. Rejects unresolved non-document conflicts and invalid merged YAML frontmatter.
7. Verifies that live `main` and active collaborative state did not change mid-import; transient live changes are retried.
8. Applies imported source through the canonical Yjs document model, persists Yjs state, and refreshes conversion seeds.
9. Fast-forwards the live worktree to the prepared merge result.
10. Writes any conflict comments, reconciles project structure, records import status, and mirrors live `main` back to the bare remote.

Active collaborators remain connected. A Git edit updates their active document. An attempted delete or rename of an active document preserves the active path and creates a conflict comment.

Relevant source: `GitRemoteService.importCandidateAttempt` and the live collaboration tests under `apps/writer-server/test/git-live-collab.test.ts`.

## Quarto project structure

After an import, added `.qmd`/`.md` files are added to Quarto structure, deleted files are removed, and renames update references. This reconciliation is skipped when the pushed changes include `_quarto.yml` or `_quarto.yaml`; a pushed config is treated as authoritative.

## Read-only and ignored files

Readable but not writable through Git:

- `*.comments.json`
- `*.chat.json`

Ignored and forbidden server state:

- `*.ystate` and derived forms
- `*.comments.ystate`
- `*.chat.ystate`
- `*.conversion-seeds.json`
- `*.bak`
- BeeWriter atomic-write temp files

Generated Quarto output and dependency folders are ignored by the managed project `.gitignore`, including `.quarto/`, `_book/`, `_site/`, `_manuscript/`, `*_files/`, and `node_modules/`.

## Failure diagnosis

- `401`: missing, malformed, unknown, or revoked token; or the token user is not a member of the URL's organization.
- `403`: the token user is a member but lacks `owner` or `editor` role.
- Push rejected before transfer: force-push, branch deletion, forbidden path, or non-regular entry.
- Push accepted but `main` never contains the commit: asynchronous import failed or remains pending. Look for a retained candidate ref, refresh `main`, and inspect BeeWriter's import record.
- Document conflict: live content is kept and incoming text appears in BeeWriter comments.
- Non-document conflict: import fails without changing live project files.
- Invalid frontmatter: import rejects a touched document whose merged leading YAML block does not parse.
- Active document changed during import: BeeWriter retries up to five times; continued concurrent editing can require another push after refreshing `main`.
