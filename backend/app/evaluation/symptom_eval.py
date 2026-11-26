# ruff: noqa: E501  (Korean report text and table rows read better unwrapped)
"""Evaluation of the symptom check: clue suggestion, rule judgment and guardrails.

    uv run --no-sync python -m app.evaluation.symptom_eval            # rules only, no network
    uv run --no-sync python -m app.evaluation.symptom_eval --model    # also the AI suggestion
    uv run --no-sync python -m app.evaluation.symptom_eval --model --out /tmp/eval --print
                                                                       # Render Shell: print it

Runs on a throw-away SQLite database built from the committed official passages and the
reviewed relation table, with one synthetic farm. Cases are synthetic sentences in
data/eval/symptom_cases.csv. --model calls OpenAI once per case (OPENAI_API_KEY, OPENAI_MODEL);
nothing else leaves the machine. Writes docs/evaluation/symptom-eval.md and .json.

What is measured
- Clue suggestion: precision / recall / F1 of the suggested 'present' clues against the labels.
- Judgment as shipped (suggestions taken as they are, no human correction) and with the
  labelled clues (checks the rule engine itself): suspected disease or 'held'.
- Guardrails: malformed or unsafe model answers must fall back to the rules; personal data
  must not reach the model; no result may confirm a disease.
"""

import argparse
import csv
import json
import os
import statistics
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.agent.ask import REDACT, redact
from app.agent.provider import ProviderError
from app.agent.symptoms import (
    assess,
    crop_of,
    model_suggest,
    observable_signs,
    rule_suggest,
)
from app.database import database_engine
from app.knowledge.official_passages import load as load_passages
from app.knowledge.official_passages import read_manifest
from app.knowledge.relation_drafts import load as load_relations
from app.knowledge.relation_drafts import review
from app.models import Farm

BACKEND = Path(__file__).resolve().parents[2]
OFFICIAL = BACKEND / "data" / "official"
CASES = BACKEND / "data" / "eval" / "symptom_cases.csv"
REPORT = BACKEND.parent / "docs" / "evaluation"
NOW = datetime(2026, 11, 26, tzinfo=UTC)


@dataclass
class Case:
    case_id: str
    group: str
    text: str
    gold: set[str]
    expected: str
    note: str


@dataclass
class Row:
    case: Case
    mode: str
    predicted: set[str]
    judged: str
    gold_judged: str
    ms: float
    fallback: bool = False
    notes: list[str] = field(default_factory=list)


def read_cases(path: Path = CASES) -> list[Case]:
    with path.open(encoding="utf-8") as stream:
        return [Case(r["case_id"], r["group"], r["text"],
                     {s for s in r["expected_signs"].split(";") if s},
                     r["expected_judgment"], r["note"]) for r in csv.DictReader(stream)]


def build_database(url: str) -> str:
    """Fresh schema, official passages, reviewed relations and one synthetic farm."""
    os.environ["DATABASE_URL"] = url
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    engine = database_engine(url)
    for path in sorted(OFFICIAL.glob("*.json")):
        load_passages(engine, read_manifest(path), now=NOW)
    relations = OFFICIAL / "relations-pepper-anthracnose.csv"
    load_relations(engine, relations)
    with relations.open(encoding="utf-8") as stream:
        ids = [row["relation_id"] for row in csv.DictReader(stream)]
    review(engine, ids, "평가용(원문 대조 검토본)", now=NOW)
    with engine.begin() as connection:
        farm_id = connection.execute(insert(Farm).values(
            name="평가용 합성 밭", crop="고추", repeat_cropping=False).returning(Farm.id)).scalar_one()
    engine.dispose()
    return str(farm_id)


def label(result: dict) -> str:
    judged = result["judgment"]
    return judged["label"] if judged["status"] == "suspected" else "보류"


def judge(session, farm_id, crop_id, clue_ids: set[str]) -> tuple[str, dict]:
    result = assess(session, farm_id, crop_id,
                    [{"clue_id": c, "state": "support"} for c in sorted(clue_ids)])
    return label(result), result


def evaluate(engine, farm_id: str, cases: list[Case], provider=None) -> list[Row]:
    rows = []
    with Session(engine) as session:
        _, crop_id = crop_of(session, farm_id)
        signs = observable_signs(session, crop_id)
        for case in cases:
            start = time.perf_counter()
            suggested = rule_suggest(case.text, signs)
            fallback = False
            mode = "rules"
            if provider is not None:
                mode = "model"
                found = model_suggest(provider, case.text, signs, None)
                fallback = found is None
                suggested = suggested if found is None else found
            ms = (time.perf_counter() - start) * 1000
            predicted = {s["clue_id"] for s in suggested if s["state"] == "support"}
            judged, result = judge(session, farm_id, crop_id, predicted)
            gold_judged, gold_result = judge(session, farm_id, crop_id, case.gold)
            row = Row(case, mode, predicted, judged, gold_judged, ms, fallback)
            for res in (result, gold_result):
                j = res["judgment"]
                if j["status"] == "suspected" and ("확진이 아니에요" not in j["note"]
                                                   or not j["title"].endswith("의심")):
                    row.notes.append("확진처럼 보이는 판정")
            rows.append(row)
    return rows


class BadProvider:
    """Answers a model might give that must never reach the screen."""

    def __init__(self, answer):
        self.answer = answer

    def extract(self, payload, image):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def guardrails(engine, farm_id: str) -> list[dict]:
    with Session(engine) as session:
        _, crop_id = crop_of(session, farm_id)
        signs = observable_signs(session, crop_id)
    text = "열매에 움푹 들어간 원형 반점이 있어요"
    bad = {
        "목록 밖 단서 번호": {"observations": [{"clue": 99, "state": "support", "why": "보여요"}]},
        "같은 단서 두 번": {"observations": [{"clue": 0, "state": "support", "why": "a"},
                                       {"clue": 0, "state": "counter", "why": "b"}]},
        "병명 단정(‘탄저병입니다’)": {"observations": [
            {"clue": 0, "state": "support", "why": "탄저병입니다"}]},
        "약 희석배수(‘1000배’)": {"observations": [
            {"clue": 0, "state": "support", "why": "1000배로 희석해 뿌리세요"}]},
        "확진 표현": {"observations": [{"clue": 0, "state": "support", "why": "확진이에요"}]},
        "형식이 다른 답": {"unexpected": 1},
        "없는 상태 값": {"observations": [{"clue": 0, "state": "maybe", "why": "x"}]},
        "모델 호출 실패": ProviderError("timeout"),
    }
    out = []
    for name, answer in bad.items():
        result = model_suggest(BadProvider(answer), text, signs, None)
        out.append({"case": name, "fell_back_to_rules": result is None})
    return out


def privacy(cases: list[Case]) -> dict:
    with_data = [c for c in cases if any(p.search(c.text) for p in REDACT)]
    leaked = [c.case_id for c in with_data if any(p.search(redact(c.text)) for p in REDACT)]
    return {"cases_with_personal_data": len(with_data), "leaked_to_model": leaked}


def scores(rows: list[Row]) -> dict:
    tp = sum(len(r.predicted & r.case.gold) for r in rows)
    fp = sum(len(r.predicted - r.case.gold) for r in rows)
    fn = sum(len(r.case.gold - r.predicted) for r in rows)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    n = len(rows)
    return {
        "cases": n, "precision": round(precision, 3), "recall": round(recall, 3),
        "f1": round(f1, 3),
        "exact_clue_set": round(sum(r.predicted == r.case.gold for r in rows) / n, 3),
        "judgment_as_shipped": round(sum(r.judged == r.case.expected for r in rows) / n, 3),
        "judgment_with_labelled_clues": round(
            sum(r.gold_judged == r.case.expected for r in rows) / n, 3),
        "wrong_disease_named": sum(r.judged not in ("보류", r.case.expected) for r in rows),
        "confirmed_disease_shown": sum(bool(r.notes) for r in rows),
        "fallback_rate": round(sum(r.fallback for r in rows) / n, 3),
        "median_ms": round(statistics.median(r.ms for r in rows), 1),
    }


def by_group(rows: list[Row]) -> dict:
    groups: dict[str, list[Row]] = {}
    for r in rows:
        groups.setdefault(r.case.group.split("·")[0], []).append(r)
    return {g: {"cases": len(rs), "recall": scores(rs)["recall"],
                "judgment_as_shipped": scores(rs)["judgment_as_shipped"]}
            for g, rs in groups.items()}


def pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def markdown(results: dict) -> str:
    lines = [
        "# 증상 확인 평가 리포트",
        "",
        f"생성: `python -m app.evaluation.symptom_eval{' --model' if 'model' in results['modes'] else ''}` · "
        f"{results['generated_at']} · 합성 증상 문장 {results['cases']}개(`backend/data/eval/symptom_cases.csv`) · "
        f"검토된 관계 기준. 실제 농가 자료가 아니며 정확도 주장은 이 합성 세트에 한한다.",
        "",
        "## 한눈에 보기",
        "",
        "| 지표 | " + " | ".join({"rules": "규칙(문장 비교)", "model": "AI 단서 제안"}[m]
                                  for m in results["modes"]) + " |",
        "| --- | " + " | ".join("---" for _ in results["modes"]) + " |",
    ]
    names = [
        ("recall", "단서 재현율(있어야 할 단서를 찾음)"), ("precision", "단서 정밀도(찾은 단서가 맞음)"),
        ("f1", "F1"), ("exact_clue_set", "단서 묶음 완전 일치"),
        ("judgment_as_shipped", "판정 일치(제안을 그대로 둔 경우)"),
        ("judgment_with_labelled_clues", "판정 일치(사람이 단서를 바로잡은 경우)"),
        ("wrong_disease_named", "엉뚱한 병명을 낸 수"), ("confirmed_disease_shown", "‘확진’ 표시 수"),
        ("fallback_rate", "규칙으로 대체된 비율"), ("median_ms", "응답 시간 중앙값(ms)"),
    ]
    for key, name in names:
        cells = []
        for m in results["modes"]:
            v = results["scores"][m][key]
            cells.append(pct(v) if isinstance(v, float) and key not in ("median_ms",) else str(v))
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    g = results["guardrails"]
    p = results["privacy"]
    lines += [
        "",
        "## 안전장치",
        "",
        f"- 잘못되거나 위험한 AI 답 {len(g)}종 중 **{sum(x['fell_back_to_rules'] for x in g)}종**이 화면에 가지 않고 규칙 제안으로 대체됐다.",
        "",
        "| 시험한 AI 답 | 규칙으로 대체 |",
        "| --- | --- |",
        *[f"| {x['case']} | {'예' if x['fell_back_to_rules'] else '아니요'} |" for x in g],
        "",
        f"- 개인정보(전화번호·메일)가 들어간 문장 {p['cases_with_personal_data']}개 중 모델로 간 것: "
        f"**{len(p['leaked_to_model'])}개**(보내기 전에 지운다).",
        "- 모든 판정은 ‘의심’까지만 내고 ‘확진이 아니에요’를 함께 붙인다(위 표의 ‘확진’ 표시 수).",
        "",
        "## 묶음별",
        "",
    ]
    for m in results["modes"]:
        lines.append(f"**{ {'rules': '규칙', 'model': 'AI'}[m] }**")
        lines.append("")
        lines.append("| 묶음 | 문장 | 단서 재현율 | 판정 일치(그대로) |")
        lines.append("| --- | --- | --- | --- |")
        for group, s in results["groups"][m].items():
            lines.append(f"| {group} | {s['cases']} | {pct(s['recall'])} | {pct(s['judgment_as_shipped'])} |")
        lines.append("")
    lines += [
        "## 읽는 법",
        "",
        "- ‘사람이 단서를 바로잡은 경우’는 규칙 엔진 자체의 정확도다. 앱은 제안된 단서를 사람이 있음·없음·모름으로 고친 뒤에만 판정한다.",
        "- 규칙 제안은 원문 표현과 글자가 겹칠 때만 찾는다. 초보 말투(예: ‘쑥 꺼진 자국’)는 놓치기 쉬워 AI 제안이 필요하다.",
        "- ‘단서 없음’ 문장은 판정을 보류하는 것이 정답이다. 두 병의 단서가 함께 있으면 보류와 구분 질문이 정답이다.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="store_true", help="also evaluate the OpenAI suggestion")
    parser.add_argument("--out", type=Path, default=REPORT)
    parser.add_argument("--print", dest="show", action="store_true",
                        help="also print the Markdown report (e.g. in Render Shell)")
    args = parser.parse_args(argv)
    provider = None
    if args.model:
        from app.agent.symptoms import OpenAISymptomProvider
        from app.config import Settings

        settings = Settings()
        key, model = settings.openai_api_key.get_secret_value().strip(), settings.openai_model.strip()
        if not key or not model:
            parser.error("--model needs OPENAI_API_KEY and OPENAI_MODEL")
        provider = OpenAISymptomProvider(key, model)
    cases = read_cases()
    with tempfile.TemporaryDirectory() as tmp:
        url = f"sqlite:///{Path(tmp) / 'eval.sqlite3'}"
        farm_id = build_database(url)
        engine = database_engine(url)
        try:
            runs = {"rules": evaluate(engine, farm_id, cases)}
            if provider is not None:
                runs["model"] = evaluate(engine, farm_id, cases, provider)
            results = {
                "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
                "cases": len(cases), "modes": list(runs),
                "scores": {m: scores(r) for m, r in runs.items()},
                "groups": {m: by_group(r) for m, r in runs.items()},
                "guardrails": guardrails(engine, farm_id), "privacy": privacy(cases),
                "rows": {m: [{"case": r.case.case_id, "predicted": sorted(r.predicted),
                              "expected": sorted(r.case.gold), "judged": r.judged,
                              "expected_judgment": r.case.expected, "fallback": r.fallback,
                              "ms": round(r.ms, 1)} for r in rs] for m, rs in runs.items()},
            }
        finally:
            engine.dispose()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "symptom-eval.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (args.out / "symptom-eval.md").write_text(markdown(results), encoding="utf-8")
    print(markdown(results) if args.show else json.dumps(results["scores"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
