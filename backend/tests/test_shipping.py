import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_publish  # noqa: E402
import ship  # noqa: E402


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "backend/.env.local",
        "data/local/raw.csv",
        "prototypes/local-checklist/data/a.json",
        "db.sqlite3",
        "private.key",
        "state.json.bak",
        "frontend/.ENV.local",
    ],
)
def test_local_files_blocked(path):
    assert check_publish.inspect_blob(path, b"ordinary data")


def test_safe_source_and_examples():
    assert not check_publish.inspect_blob("app.py", b"print('hello')")
    assert not check_publish.inspect_blob(".env.example", b"API_KEY=\nDATABASE_URL=\n")
    assert check_publish.inspect_blob(".env.example", b"API_KEY=nonempty\n")
    token = ("gh" + "p_" + "a" * 36).encode()
    assert check_publish.inspect_blob("source.py", token)
    assert check_publish.inspect_blob("link", b"../../.env", "120000")
    assert check_publish.inspect_blob("large.bin", b"x" * (5 * 1024 * 1024 + 1))


def test_staged_and_deleted_historical_secret(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, stderr=subprocess.DEVNULL)

    git("init", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Synthetic Test")
    (tmp_path / "ok.py").write_text("print('hello')")
    git("add", "ok.py")
    git("commit", "-m", "base")
    base = git("rev-parse", "HEAD").decode().strip()
    monkeypatch.chdir(tmp_path)
    assert not check_publish.check_staged()
    (tmp_path / ".env").write_text("API_KEY=synthetic-test-only")
    git("add", ".env")
    assert check_publish.check_staged()
    git("commit", "-m", "synthetic bad commit")
    git("rm", ".env")
    git("commit", "-m", "remove fixture")
    assert not check_publish.check_tree("HEAD")
    assert check_publish.check_range(base)


def test_merge_gate_exact_head_and_all_required_checks():
    checks = [
        {"name": name, "status": "COMPLETED", "conclusion": "SUCCESS"}
        for name in ("backend", "frontend", "secrets")
    ]
    pr = {"headRefOid": "abc", "statusCheckRollup": checks}
    assert ship.required_checks_pass(pr, "abc")
    assert not ship.required_checks_pass(pr, "different")
    assert not ship.required_checks_pass(pr | {"statusCheckRollup": []}, "abc")
    assert not ship.required_checks_pass(pr | {"statusCheckRollup": checks[:2]}, "abc")
    for result in ("FAILURE", "SKIPPED", "CANCELLED"):
        bad = checks[:-1] + [checks[-1] | {"conclusion": result}]
        assert not ship.required_checks_pass(pr | {"statusCheckRollup": bad}, "abc")
    extra = checks + [{"name": "extra", "status": "IN_PROGRESS", "conclusion": None}]
    assert not ship.required_checks_pass(pr | {"statusCheckRollup": extra}, "abc")


def test_unstaged_changes_are_preserved(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, stderr=subprocess.DEVNULL)

    git("init")
    (tmp_path / "unrelated.py").write_text("user work")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ship.ShipError):
        ship.clean_worktree_except_index()
    assert (tmp_path / "unrelated.py").read_text() == "user work"


def test_ship_pushes_and_reuses_existing_pr_without_merging(tmp_path, monkeypatch):
    import json
    from argparse import Namespace

    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    subprocess.check_call(["git", "init", "--bare", str(remote)], stdout=subprocess.DEVNULL)
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, stderr=subprocess.DEVNULL)

    git("init", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Synthetic Test")
    (repo / "source.py").write_text("print('base')")
    git("add", ".")
    git("commit", "-m", "base")
    git("remote", "add", "origin", str(remote))
    git("push", "-u", "origin", "main")
    git("switch", "-c", "feat/test")
    (repo / "source.py").write_text("print('changed')")
    body = tmp_path / "pr.md"
    body.write_text("Synthetic change and validation", encoding="utf-8")
    monkeypatch.setattr(ship, "ROOT", repo)
    monkeypatch.setattr(ship, "checks", lambda: None)
    monkeypatch.setattr(
        ship.shutil, "which", lambda name: "/synthetic/gh" if name == "gh" else name
    )
    actual_run = ship.run
    calls = []

    def run(args, capture=False):
        if args[0] != "gh":
            return actual_run(args, capture)
        calls.append(args)
        if args[1:3] == ["pr", "list"]:
            return json.dumps(
                [{"number": 1, "url": "https://example.invalid/pr/1", "isDraft": False}]
            )
        if args[1:3] == ["pr", "view"]:
            return json.dumps(
                {
                    "url": "https://example.invalid/pr/1",
                    "headRefOid": git("rev-parse", "HEAD").decode().strip(),
                    "statusCheckRollup": [],
                    "isDraft": False,
                }
            )
        return ""

    monkeypatch.setattr(ship, "run", run)
    args = Namespace(body_file=body, paths=["source.py"], title="feat: synthetic", merge=False)
    monkeypatch.chdir(repo)
    ship.ship(args)
    sha = git("rev-parse", "HEAD").decode().strip()
    assert sha in git("ls-remote", "origin", "refs/heads/feat/test").decode()
    ship.ship(args)
    assert git("rev-parse", "HEAD").decode().strip() == sha
    assert not any(call[1:3] == ["pr", "merge"] for call in calls)
    args.merge = True
    with pytest.raises(ship.ShipError, match="required CI"):
        ship.ship(args)
    assert not any(call[1:3] == ["pr", "merge"] for call in calls)
