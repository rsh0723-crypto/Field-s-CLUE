---
name: ship
description: Use when the user says 올려줘, 업로드해줘, GitHub에 올려줘, or requests commit/push/PR for Field-s-CLUE.
---

# Upload reviewed changes

The user's “올려줘” authorizes review, relevant fixes, validation, commit, push to a feature
branch, and creating/updating its PR. Do these without repeatedly asking for the same permission.
Read AGENTS.md and docs/shipping.md first. Use the current isolated checkout; do not create a
worktree unless explicitly requested. Preserve unrelated user changes and never reset them.

Inspect status, branch, remotes, diff, main divergence, existing PR, and the available credentials.
Use injected Git authentication. Test access before asking for any new login/credential;
never ask for a token in chat. Separate Git transport from GitHub API availability.
Read/write only the intended repository. Do not run migration/deploy or push directly to main.

Review filenames and content for .env, keys, local observations, personal records, generated files,
and archives. The scanner is heuristic and does not replace the diff review.
Select reviewed source paths explicitly. If unrelated changes remain, do not stage or discard them
merely to make the script proceed; report the concrete conflict and finish independent work.

Write a concise PR title/body with problem, resulting behavior, checks actually executed and limits.
Save the body outside the checkout. Run:

`python scripts/ship.py --title "<reviewed title>" --body-file <temp-file> --paths <reviewed paths>`

The script runs frozen installs/checks, validates staged content and commits about to be pushed,
commits and pushes, then creates or updates a PR with gh. No --force, --admin, or bypass flags.
No migration, deployment, publication, auto-approval, or main merge is implied by “올려줘”.
An explicit merge request additionally authorizes --merge, but only if backend/frontend/secrets
checks all succeed on the exact PR head. Missing/zero/pending checks are not success.
Drafts must only become ready as part of that explicit, verified merge request.

Report commit, remote branch, PR URL, checks and merge separately. If an external API is blocked,
finish valid checks and the permitted push, and say precisely what is still blocked.
Do not claim PR/CI/merge success from push output. Never weaken network policy or checks to proceed.
