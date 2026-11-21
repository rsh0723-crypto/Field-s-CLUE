"""Warn when an open PR changes the same files as other open PRs (Claude·Codex coordination)."""

import argparse
import json
import os
import re
import subprocess
import sys

# Files that many PRs touch by design; listed separately so real overlaps stand out.
SHARED = {
    "README.md",
    "AGENTS.md",
    "docs/architecture.md",
    "docs/codex-handoff.md",
    "docs/development.md",
    "backend/app/main.py",
    "backend/migrations/env.py",
    "frontend/package-lock.json",
}


class OverlapError(Exception):
    pass


def gh_json(*args):
    result = subprocess.run(
        ("gh", *args), check=False, capture_output=True, text=True, encoding="utf-8", timeout=60
    )
    if result.returncode:
        raise OverlapError("열린 PR 정보를 읽지 못했습니다. Actions 권한을 확인하세요.")
    return json.loads(result.stdout)


def pr_files(repo, number):
    data = gh_json("pr", "view", str(number), "--repo", repo, "--json", "files")
    return {item["path"] for item in data.get("files", [])}


def find_overlaps(current, others):
    """Return [(number, title, head, real_paths, shared_paths)] sorted by PR number."""
    found = []
    for number, (title, head, files) in sorted(others.items()):
        common = current & files
        if common:
            real = sorted(path for path in common if path not in SHARED)
            shared = sorted(path for path in common if path in SHARED)
            found.append((number, title, head, real, shared))
    return found


def report(number, overlaps):
    if not overlaps:
        return f"PR #{number}: 다른 열린 PR과 겹치는 파일이 없습니다.\n"
    lines = [f"## PR #{number}와 같은 파일을 고치는 열린 PR\n"]
    for other, title, head, real, shared in overlaps:
        lines.append(f"- #{other} `{head}` {title}")
        if real:
            lines.append(f"  - 겹치는 파일: {', '.join(f'`{p}`' for p in real)}")
        if shared:
            lines.append(f"  - 공용 파일(줄 추가만): {', '.join(f'`{p}`' for p in shared)}")
    lines.append("\n병합 순서를 PR 본문에 적고, 늦게 병합되는 쪽이 main을 받아 정리하세요.")
    lines.append("규칙: docs/agent-coordination.md")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--number", required=True, type=int)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        raise OverlapError("저장소 형식을 확인하세요.")
    current = pr_files(args.repo, args.number)
    listed = gh_json(
        "pr", "list", "--repo", args.repo, "--state", "open", "--limit", "50",
        "--json", "number,title,headRefName",
    )
    others = {
        item["number"]: (item["title"], item["headRefName"], pr_files(args.repo, item["number"]))
        for item in listed
        if item["number"] != args.number
    }
    overlaps = find_overlaps(current, others)
    text = report(args.number, overlaps)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text)
    print(text)
    for other, _title, head, real, _shared in overlaps:
        if real:
            print(f"::warning::PR #{other} ({head})와 같은 파일을 고칩니다: {', '.join(real[:10])}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OverlapError as error:
        print(f"::warning::{error}")
        sys.exit(0)
