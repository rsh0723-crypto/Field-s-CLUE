"""Create an idempotent Draft PR on GitHub's runner, without a personal token."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


class PRError(Exception):
    pass


def run(*args):
    return subprocess.run(
        args, check=False, capture_output=True, text=True, encoding="utf-8", timeout=45
    )


def checked(*args):
    result = run(*args)
    if result.returncode:
        raise PRError("Git/PR 조회에 실패했습니다. Actions 권한과 실행 상태를 확인하세요.")
    return result.stdout.strip()


def existing(repo, head, base):
    raw = checked(
        "gh", "pr", "list", "--repo", repo, "--head", head, "--base", base,
        "--state", "open", "--json", "url",
    )
    values = json.loads(raw)
    if not isinstance(values, list):
        raise PRError("기존 PR 목록을 확인하지 못했습니다.")
    return values[0]["url"] if values else None


def open_draft(repo, head, base="main"):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise PRError("저장소 형식을 확인하세요.")
    if base != "main" or not head.startswith(("feat/", "fix/", "chore/", "codex/")):
        raise PRError("허용된 작업 브랜치에서 main으로 보내는 PR만 지원합니다.")
    diff = run("git", "diff", "--quiet", f"origin/{base}...HEAD")
    if diff.returncode == 0:
        return "변경 파일이 없어 PR을 생성하지 않았습니다."
    if diff.returncode != 1:
        raise PRError("기준 브랜치와 변경을 비교하지 못했습니다.")
    found = existing(repo, head, base)
    if found:
        return f"기존 PR 유지: {found}"
    title = checked("git", "log", "-1", "--format=%s")[:200] or f"작업 검토: {head}"
    commits = checked("git", "log", "--max-count=20", "--format=- %s", f"origin/{base}..HEAD")
    body = (
        "## 변경\n\n"
        f"`{head}` 브랜치의 변경을 검토하기 위한 자동 Draft PR입니다.\n\n{commits}\n\n"
        "## 검증\n\n"
        "Project CI가 같은 브랜치의 push에서 실행됩니다. 이 PR 생성은 검사 통과를 뜻하지 않습니다.\n"
        "Checks 또는 Actions에서 린트·테스트·빌드·비밀값 검사 결과를 확인하세요.\n\n"
        "## 사람의 확인\n\n"
        "- 변경 목적·검증 결과·남은 결정을 보완하세요.\n"
        "- 검토 준비가 되면 Ready for review를 누르세요. 해당 경로는 Claude 1차 검토가 실행됩니다.\n"
        "- 최종 검토와 main 병합은 사람이 합니다. 이 작업은 승인·병합·배포하지 않습니다.\n"
    )
    with tempfile.TemporaryDirectory(prefix="fields-clue-pr-") as directory:
        path = Path(directory) / "body.md"
        path.write_text(body, encoding="utf-8")
        result = run(
            "gh", "pr", "create", "--repo", repo, "--base", base, "--head", head,
            "--draft", "--title", title, "--body-file", str(path),
        )
    if result.returncode:
        # A person or the local Codex wrapper may have created a PR after our first query.
        found = existing(repo, head, base)
        if found:
            return f"기존 PR 유지: {found}"
        raise PRError(
            "PR 생성에 실패했습니다. Settings → Actions → General → Workflow permissions의 "
            "Allow GitHub Actions to create and approve pull requests를 확인한 뒤 다시 실행하세요. "
            "이 스크립트는 PR 승인·병합은 실행하지 않습니다."
        )
    return f"Draft PR 생성: {result.stdout.strip()}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args(argv)
    try:
        print(open_draft(args.repo, args.head))
        return 0
    except (PRError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(
            str(error) if isinstance(error, PRError) else "PR 처리에 실패했습니다. 실행 상태를 확인하세요.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
