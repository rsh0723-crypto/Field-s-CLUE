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
