---
name: ship
description: Validate completed changes, publish a PR, and report CI results for Field's CLUE. Never merges or deploys.
---

Read automation/ship.md and automation/README.md before using this skill.
Scope is completed code → local validation → push → PR → CI report. Do not merge or deploy.
Inspect the user's requested scope first. A request to validate only does not authorize remote writes.
Create a work branch if necessary. Review changed paths and run automation/check_sensitive.py before staging.
Stage specific reviewed files only, then commit. Never force-add ignored files or force-push.
Write the PR body to work/pr-body.md with purpose, changes, actual checks and remaining limitations.
For validation only, run python3 automation/ship.py. When the user requests shipping or PR publication,
run python3 automation/ship.py --publish --title "..." --body-file work/pr-body.md.
Use --base only for an explicitly identified stacked PR base. Default is main.
Report the PR URL and the exact gate result; missing checks, timeout or API errors never mean success.
Do not change GitHub permissions or apply remote migrations. Do not create messages/comments separately.

If gh API access is forbidden but the GitHub connector is available, run the same local validation first.
For an authorized PR publication, git push the validated commit and use the connector to create/find the PR
and read checks. Verify the exact head SHA and all REQUIRED names from automation/gates.py.
Do not report PASS unless all checks succeeded and mergeability is confirmed; report unknown data explicitly.
