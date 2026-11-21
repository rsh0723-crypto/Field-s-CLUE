"""Exercise PR creation without real GitHub requests or credentials."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/github/open_draft_pr.py"
spec = importlib.util.spec_from_file_location("fields_clue_open_pr", SCRIPT)
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)
REPO, HEAD = "example/fields-clue", "feat/test"
URL = "https://github.com/example/fields-clue/pull/100"


def transport(monkeypatch, *, found=None, create_code=0, diff_code=1, list_code=0):
    calls, bodies = [], []
    lists = iter(found or [[], []])

    def execute(args, **kwargs):
        assert "shell" not in kwargs
        calls.append(args)
        code, output = 0, ""
        if args[:3] == ("git", "diff", "--quiet"):
            code = diff_code
        elif args[:3] == ("gh", "pr", "list"):
            code, output = list_code, json.dumps(next(lists))
        elif args[:3] == ("gh", "pr", "create"):
            code, output = create_code, URL
            body_file = Path(args[args.index("--body-file") + 1])
            bodies.append(body_file.read_text(encoding="utf-8"))
        elif args[:3] == ("git", "log", "-1"):
            output = 'feat: literal $(touch /tmp/should-not-exist) `quotes`'
        elif args[:2] == ("git", "log"):
            output = "- Synthetic change"
        else:
            pytest.fail(f"Unexpected command: {args[:3]}")
        return subprocess.CompletedProcess(args, code, output, "synthetic failure" if code else "")

    monkeypatch.setattr(pr.subprocess, "run", execute)
    return calls, bodies


def test_creation_is_draft_and_arguments_not_shell_code(monkeypatch):
    calls, bodies = transport(monkeypatch)
    assert pr.open_draft(REPO, HEAD) == f"Draft PR 생성: {URL}"
    create = next(c for c in calls if c[:3] == ("gh", "pr", "create"))
    assert "--draft" in create
    assert create[create.index("--head") + 1] == HEAD
    assert create[create.index("--base") + 1] == "main"
    assert "$(touch" in create[create.index("--title") + 1]
    assert "검사 통과를 뜻하지 않습니다" in bodies[0]
    assert "Ready for review" in bodies[0]
    assert not any(c[1:3] in (("pr", "merge"), ("pr", "review")) for c in calls)


def test_existing_pr_is_not_created_or_overwritten(monkeypatch):
    calls, bodies = transport(monkeypatch, found=[[{"url": URL}]])
    assert pr.open_draft(REPO, HEAD) == f"기존 PR 유지: {URL}"
    assert not bodies
    assert not any(c[:3] == ("gh", "pr", "create") for c in calls)


def test_race_with_human_or_local_wrapper_reuses_pr(monkeypatch):
    transport(monkeypatch, found=[[], [{"url": URL}]], create_code=1)
    assert pr.open_draft(REPO, HEAD) == f"기존 PR 유지: {URL}"


def test_actions_creation_disabled_is_reported_not_success(monkeypatch, capsys):
    transport(monkeypatch, create_code=1)
    assert pr.main(["--repo", REPO, "--head", HEAD]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "Allow GitHub Actions to create and approve pull requests" in captured.err


def test_no_diff_skips_github_and_diff_failure_stops(monkeypatch):
    calls, _ = transport(monkeypatch, diff_code=0)
    assert "변경 파일이 없어" in pr.open_draft(REPO, HEAD)
    assert len(calls) == 1
    transport(monkeypatch, diff_code=128)
    with pytest.raises(pr.PRError, match="비교하지 못했습니다"):
        pr.open_draft(REPO, HEAD)


@pytest.mark.parametrize("repo,head", [
    ("example/repo; injected", HEAD), (REPO, "main"), (REPO, "unapproved/test"),
])
def test_invalid_target_is_rejected_without_commands(monkeypatch, repo, head):
    calls, _ = transport(monkeypatch)
    with pytest.raises(pr.PRError):
        pr.open_draft(repo, head)
    assert not calls


def test_list_failure_does_not_try_blind_creation(monkeypatch):
    calls, _ = transport(monkeypatch, list_code=1)
    with pytest.raises(pr.PRError):
        pr.open_draft(REPO, HEAD)
    assert not any(c[:3] == ("gh", "pr", "create") for c in calls)


def test_timeout_is_safe_and_unsuccessful(monkeypatch, capsys):
    def timeout(*args):
        raise subprocess.TimeoutExpired("synthetic", 45)

    monkeypatch.setattr(pr, "run", timeout)
    assert pr.main(["--repo", REPO, "--head", HEAD]) == 1
    assert "PR 처리에 실패" in capsys.readouterr().err
