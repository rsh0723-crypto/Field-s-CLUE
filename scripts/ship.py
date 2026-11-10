"""Reviewed paths -> checks -> commit -> push -> PR. Merge requires --merge."""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from check_publish import check_range, check_staged, git, inspect_blob

ROOT = Path(__file__).resolve().parents[1]


class ShipError(Exception):
    pass


def run(args, capture=False):
    result = subprocess.run(
        args, cwd=ROOT, text=True, capture_output=capture, check=False
    )
    if result.returncode:
        # Do not echo full command arguments, PR bodies, or credential-bearing errors.
        detail = ""
        if capture and Path(args[0]).name == "gh":
            if "Forbidden" in result.stderr:
                detail = ": GitHub API access denied"
            elif "auth login" in result.stderr:
                detail = ": GitHub CLI login required"
        raise ShipError(
            f"Command failed: {Path(args[0]).name} (exit {result.returncode}){detail}"
        )
    return result.stdout.strip() if capture else ""


def uv_command():
    if shutil.which("uv"):
        return ["uv"]
    if importlib.util.find_spec("uv"):
        return [sys.executable, "-m", "uv"]
    raise ShipError("uv is missing. Install uv before shipping.")


def required_checks_pass(pr, sha):
    if pr.get("headRefOid") != sha:
        return False
    checks = pr.get("statusCheckRollup") or []
    required = {"backend", "frontend", "secrets"}
    found = set()
    for check in checks:
        if "status" in check and (
            check["status"] != "COMPLETED" or check.get("conclusion") != "SUCCESS"
        ):
            return False
        if check.get("name") in required:
            if (
                check.get("status") != "COMPLETED"
                or check.get("conclusion") != "SUCCESS"
            ):
                return False
            found.add(check["name"])
        if check.get("conclusion") in {
            "FAILURE",
            "CANCELLED",
            "TIMED_OUT",
            "ACTION_REQUIRED",
        }:
            return False
        if check.get("state") in {"FAILURE", "ERROR", "PENDING"}:
            return False
    return found == required


def checks():
    uv = uv_command()
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise ShipError("Node.js 24/npm is missing.")
    generated = ROOT / "frontend/next-env.d.ts"
    original = generated.read_bytes()
    try:
        run(uv + ["sync", "--project", "backend", "--frozen"])
        run(uv + ["run", "--project", "backend", "ruff", "check", "backend", "scripts"])
        run(uv + ["run", "--project", "backend", "pytest", "backend/tests"])
        run([npm, "ci", "--prefix", "frontend"])
        for command in ("lint", "typecheck", "build"):
            run([npm, "run", command, "--prefix", "frontend"])
    finally:
        # Next switches this generated import between dev/build directories.
        current = generated.read_bytes()
        normalize = lambda b: b.replace(b".next/dev/types/", b".next/types/")
        if normalize(current) == normalize(original):
            generated.write_bytes(original)
        elif current != original:
            raise ShipError("next-env.d.ts changed unexpectedly; preserved for review.")


def clean_worktree_except_index():
    if git("diff", "--name-only", "-z") or git(
        "ls-files", "--others", "--exclude-standard", "-z"
    ):
        raise ShipError(
            "Unstaged or untracked files remain. Review/stage intended paths; do not discard them."
        )


def ship(args):
    os.chdir(ROOT)
    if (
        not args.body_file.is_file()
        or not args.body_file.read_text(encoding="utf-8-sig").strip()
    ):
        raise ShipError("A nonempty reviewed PR body file is required.")
    pr_issues = inspect_blob("pr-description.md", args.body_file.read_bytes())
    pr_issues += inspect_blob("pr-title.md", args.title.encode())
    if pr_issues:
        raise ShipError("Credential-like PR text blocked.")
    if args.paths:
        run(["git", "add", "--", *args.paths])
    clean_worktree_except_index()
    run(["git", "fetch", "origin", "main"])
    base = git("rev-parse", "FETCH_HEAD").decode().strip()
    issues = check_staged() + check_range(base)
    if issues:
        raise ShipError("Publish blocked:\n" + "\n".join(issues))
    index_before = git("write-tree")
    head_before = git("rev-parse", "HEAD")
    checks()
    clean_worktree_except_index()
    if git("write-tree") != index_before or git("rev-parse", "HEAD") != head_before:
        raise ShipError("Git HEAD/index changed during checks. Review and retry.")
    branch = git("branch", "--show-current").decode().strip()
    if not branch or branch in {"main", "master"}:
        branch = "ship/" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        run(["git", "switch", "-c", branch])
    if git("diff", "--cached", "--name-only", "-z"):
        run(["git", "commit", "-m", args.title])
    sha = git("rev-parse", "HEAD").decode().strip()
    clean_worktree_except_index()
    if git("rev-parse", "HEAD^{tree}").strip() != index_before.strip():
        raise ShipError(
            "Commit tree differs from the tested index; nothing was pushed."
        )
    if not git("rev-list", f"{base}..{sha}").strip():
        raise ShipError("No commits to publish relative to main.")
    run(["git", "push", "-u", "origin", f"HEAD:refs/heads/{branch}"])
    print(f"Pushed {branch} at {sha[:8]}. PR creation is the next step.", flush=True)
    if not shutil.which("gh"):
        raise ShipError("Push succeeded, but gh is missing; PR was not created.")
    prs = json.loads(
        run(
            [
                "gh",
                "pr",
                "list",
                "--head",
                branch,
                "--base",
                "main",
                "--state",
                "open",
                "--json",
                "number,url,isDraft",
            ],
            capture=True,
        )
    )
    if len(prs) > 1:
        raise ShipError("Multiple PRs found; no PR was changed.")
    if prs:
        number = str(prs[0]["number"])
        run(
            [
                "gh",
                "pr",
                "edit",
                number,
                "--title",
                args.title,
                "--body-file",
                str(args.body_file),
            ]
        )
    else:
        run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                "main",
                "--head",
                branch,
                "--title",
                args.title,
                "--body-file",
                str(args.body_file),
            ]
        )
        number = run(
            ["gh", "pr", "view", branch, "--json", "number", "--jq", ".number"],
            capture=True,
        )
    pr = json.loads(
        run(
            [
                "gh",
                "pr",
                "view",
                number,
                "--json",
                "url,headRefOid,statusCheckRollup,isDraft",
            ],
            capture=True,
        )
    )
    print("PR:", pr["url"], flush=True)
    if not args.merge:
        print("Upload complete. CI may still be running; main was not merged.")
        return
    if not required_checks_pass(pr, sha):
        raise ShipError(
            "Merge not performed: required CI is missing/pending/failed or PR head changed."
        )
    if pr["isDraft"]:
        run(["gh", "pr", "ready", number])
    run(["gh", "pr", "merge", number, "--squash", "--match-head-commit", sha])
    state = run(
        ["gh", "pr", "view", number, "--json", "state", "--jq", ".state"], capture=True
    )
    if state != "MERGED":
        raise ShipError("Merge requested but not confirmed; it may still be queued.")
    print("Merge confirmed. No deployment or DB migration was run.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True)
    parser.add_argument("--body-file", type=Path, required=True)
    parser.add_argument("--paths", nargs="+")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    args.body_file = args.body_file.resolve()
    try:
        ship(args)
    except (ShipError, subprocess.CalledProcessError, ValueError, OSError) as exc:
        print("Shipping stopped:", str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
