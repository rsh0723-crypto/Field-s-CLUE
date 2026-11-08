"""Validate committed work; optionally push, open a PR and report CI. No merge/CD."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from check_sensitive import check
from pr_gate import wait

ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd=ROOT, capture=False):
    return subprocess.run(
        list(args), cwd=cwd, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="main")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--title")
    parser.add_argument("--body-file", type=Path)
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.publish and (not args.title or not args.body_file or not args.body_file.is_file()):
        parser.error("--publish requires --title and an existing --body-file")
    run("git", "check-ref-format", "--branch", args.base)
    run("git", "fetch", "origin", f"refs/heads/{args.base}:refs/remotes/origin/{args.base}")
    base = f"origin/{args.base}"
    branch = run("git", "branch", "--show-current", capture=True).strip()
    if not branch or branch in {"main", args.base}:
        raise RuntimeError("Use a separate work branch")
    if not check(base):
        raise RuntimeError("Sensitive-file gate failed")
    if run("git", "status", "--porcelain", capture=True).strip():
        raise RuntimeError("Review and commit changes first; ship requires a clean tree")
    sha = run("git", "rev-parse", "HEAD", capture=True).strip()
    if not run("git", "rev-list", f"{base}..HEAD", capture=True).strip():
        raise RuntimeError("No commits to publish")
    run("git", "diff", "--check", base, "HEAD")
    run("uv", "sync", "--project", "backend", "--frozen")
    run("uv", "run", "--project", "backend", "ruff", "check", "backend")
    run("uv", "run", "--project", "backend", "pytest", "backend/tests")
    run("python3", "-m", "unittest", "discover", "-s", "automation/tests")
    run("npm", "ci", cwd=ROOT / "frontend")
    for task in ("lint", "typecheck", "build", "test:e2e"):
        run("npm", "run", task, cwd=ROOT / "frontend")
    if run("git", "rev-parse", "HEAD", capture=True).strip() != sha:
        raise RuntimeError("HEAD changed during validation")
    if run("git", "status", "--porcelain", capture=True).strip():
        raise RuntimeError("Validation changed tracked files; review changes before publishing")
    if not args.publish:
        print("SHIP=VALIDATED; no remote writes performed")
        return 0
    run("gh", "auth", "status")
    run("git", "push", "origin", f"HEAD:refs/heads/{branch}")
    existing = json.loads(run(
        "gh", "pr", "list", "--head", branch, "--base", args.base,
        "--json", "number", capture=True,
    ))
    if existing:
        pr = str(existing[0]["number"])
    else:
        url = run(
            "gh", "pr", "create", "--base", args.base, "--head", branch,
            "--title", args.title, "--body-file", str(args.body_file.resolve()), capture=True,
        ).strip()
        print(url)
        pr = url.rsplit("/", 1)[-1]
    return wait(pr, sha)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"SHIP=ERROR: {type(error).__name__}; see preceding command output")
        raise SystemExit(1) from None
