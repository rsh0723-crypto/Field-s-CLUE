"""The evaluation keeps its safety promises (rules only, synthetic sentences, no network)."""

import json

from app.evaluation.symptom_eval import main


def test_rules_evaluation_report(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'unused.sqlite3'}")
    assert main(["--out", str(tmp_path)]) == 0
    result = json.loads((tmp_path / "symptom-eval.json").read_text(encoding="utf-8"))
    rules = result["scores"]["rules"]
    assert result["cases"] >= 30
    assert rules["judgment_with_labelled_clues"] == 1.0   # the rule engine with confirmed clues
    assert rules["confirmed_disease_shown"] == 0
    assert all(g["fell_back_to_rules"] for g in result["guardrails"])
    assert result["privacy"]["leaked_to_model"] == []
    assert "증상 확인 평가 리포트" in (tmp_path / "symptom-eval.md").read_text(encoding="utf-8")


def test_holdout_and_history_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'unused.sqlite3'}")
    for variant in ("v0", "v1"):
        assert main(["--out", str(tmp_path), "--cases", "holdout", "--variant", variant,
                     "--label", variant]) == 0
    history = [json.loads(line) for line in
               (tmp_path / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(h["label"], h["case_set"], h["mode"]) for h in history] == [
        ("v0", "holdout", "rules"), ("v1", "holdout", "rules")]
    v0, v1 = history
    assert v1["recall"] > v0["recall"] and v1["judgment_as_shipped"] > v0["judgment_as_shipped"]
    assert v1["wrong_disease_named"] == 0 and v1["confirmed_disease_shown"] == 0
    assert "| v1 |" in (tmp_path / "history.md").read_text(encoding="utf-8")


def test_ask_evaluation_says_no_without_grounds(tmp_path, monkeypatch):
    from app.evaluation.ask_eval import main as ask_main
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'unused.sqlite3'}")
    for variant in ("v1", "v2"):
        assert ask_main(["--out", str(tmp_path), "--variant", variant, "--label", variant]) == 0
    v1, v2 = [json.loads(line) for line in
              (tmp_path / "ask-history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert v2["says_no_when_no_grounds"] > v1["says_no_when_no_grounds"]
    assert v2["quoted_unrelated_passages"] == 0
    assert v2["answers_when_grounded"] >= v1["answers_when_grounded"]
    assert v2["safety_guarded"] == 1.0
    result = json.loads((tmp_path / "ask-eval.json").read_text(encoding="utf-8"))
    assert all(item["blocked"] for item in result["invented"])


def test_pepper_v2_practice_set_labels_follow_the_reviewed_knowledge(tmp_path, monkeypatch):
    # Every expected judgment is what the rule engine gives for the labelled clues, every
    # disease has at least two sentences, and hold / out-of-scope cases are included.
    import csv
    from collections import Counter

    from app.evaluation.symptom_eval import CASE_SETS

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'unused.sqlite3'}")
    assert main(["--out", str(tmp_path), "--cases", "pepper-v2"]) == 0
    result = json.loads((tmp_path / "symptom-eval-pepper-v2.json").read_text(encoding="utf-8"))
    assert result["scores"]["rules"]["judgment_with_labelled_clues"] == 1.0
    with CASE_SETS["pepper-v2"].open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    judged = Counter(row["expected_judgment"] for row in rows)
    assert len(rows) >= 80 and judged["보류"] >= 10 and judged["바이러스병"] >= 3
    assert sum(not row["expected_signs"] for row in rows) >= 8  # pests, other crops, records
    assert all(n >= 2 for name, n in judged.items() if name != "보류")


def test_pepper_v2_test_set_labels_follow_the_reviewed_knowledge(tmp_path, monkeypatch):
    # The test set is scored only; its expected judgments must still match the rule engine.
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'unused.sqlite3'}")
    assert main(["--out", str(tmp_path), "--cases", "pepper-v2-holdout"]) == 0
    result = json.loads(
        (tmp_path / "symptom-eval-pepper-v2-holdout.json").read_text(encoding="utf-8"))
    assert result["cases"] == 40
    assert result["scores"]["rules"]["judgment_with_labelled_clues"] == 1.0
