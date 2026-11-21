"""PR overlap warnings without real GitHub requests."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/github/pr_overlap.py"
spec = importlib.util.spec_from_file_location("fields_clue_pr_overlap", SCRIPT)
overlap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(overlap)


def test_real_and_shared_overlaps_are_separated():
    current = {"frontend/src/app/page.tsx", "backend/app/main.py", "docs/new.md"}
    others = {
        12: ("WP14: drafts", "codex/wp14-auto", {"backend/app/main.py", "backend/app/x.py"}),
        9: ("feat(frontend)", "claude/a", {"frontend/src/app/page.tsx"}),
        3: ("unrelated", "feat/b", {"backend/app/y.py"}),
    }
    found = overlap.find_overlaps(current, others)
    assert [item[0] for item in found] == [9, 12]
    assert found[0][3] == ["frontend/src/app/page.tsx"] and found[0][4] == []
    assert found[1][3] == [] and found[1][4] == ["backend/app/main.py"]
    text = overlap.report(20, found)
    assert "#9" in text and "공용 파일" in text


def test_no_overlap_report():
    assert "겹치는 파일이 없습니다" in overlap.report(5, [])
