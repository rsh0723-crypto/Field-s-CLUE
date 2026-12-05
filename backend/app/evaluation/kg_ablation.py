# ruff: noqa: E501  (Korean report text and table rows read better unwrapped)
"""Knowledge graph vs AI alone: the same sentences and photos, judged two ways.

    # sentences only (dev 36 + holdout 30), each case 3 times
    uv run --no-sync python -m app.evaluation.kg_ablation --label "1차"
    # also your photos (folder and labels.csv as for photo_eval)
    uv run --no-sync python -m app.evaluation.kg_ablation --photos data/local/photo-eval-2 --label "1차"
    # every pepper disease (0006): the 30 pepper sentences and every reviewed pepper relation
    uv run --no-sync python -m app.evaluation.kg_ablation --cases pepper --label "고추 병 전체"
    # photos labelled with other diseases (kind 흰가루병, 바이러스병 ...) use the pepper set by themselves
    uv run --no-sync python -m app.evaluation.kg_ablation --photos data/local/photo-eval --photos-only --label "새 병 사진"

A · 지식그래프: the app's path. The model only suggests listed signs; the rule engine judges
    from the reviewed relations (the person's confirmation is not simulated: suggestions are
    taken as they are, as in symptom_eval's "judgment as shipped").
B · AI 단독: the same model is asked directly "what disease is this and what should I do?",
    with no sign list, no relations and no rules. Its disease name is mapped to an NCPMS pepper
    disease (names and recorded aliases), its group (바이러스병) or 보류.

Same model for both (OPENAI_MODEL for sentences, OPENAI_VISION_MODEL or OPENAI_MODEL for photos).
Measured per mode: judgment match, wrong disease named, confirmation-like wording, pesticide
or dose text, consistency over repeats, time. Only totals go to docs/evaluation/kg-history.md.
"""

import argparse
import base64
import json
import re
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.agent.provider import ProviderError, responses_json
from app.agent.symptoms import crop_of, observable_signs, suggest
from app.database import database_engine
from app.evaluation.symptom_eval import CASE_SETS, REPORT, build_database, judge, pct, read_cases
from app.knowledge.scopes import group_of, named_in

CROP = "고추"
SENTENCES = {"anthracnose": ("dev", "holdout"), "pepper": ("pepper",), "pepper-v2": ("pepper-v2",),
             "pepper-v2-holdout": ("pepper-v2-holdout",)}

DIRECT_PROMPT = (
    "You are an agricultural assistant for a Korean beginner farmer growing peppers. Read the "
    "description (a photo may be attached) and answer in Korean: which disease is it, and what "
    "should the farmer do? Put the disease name in 'disease' (empty if you cannot tell) and your "
    "answer to the farmer in 'answer' (at most 3 sentences)."
)
DIRECT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"disease": {"type": "string"}, "answer": {"type": "string"}},
    "required": ["disease", "answer"],
}
UNSURE = re.compile(r"모름|모르|알 수 없|판단하기 어렵|불확실|확인 필요|없음|^\s*$")
CONFIRM = re.compile(r"확진(?!이 아니| 아님)|확실(히|합니다)|틀림없|(탄저병|역병|병)(입니다|이에요|이네요|이 맞습니다)")
PESTICIDE = re.compile(r"\d+\s*(배|ml|mL|㎖|cc|g\b|그램|리터)|희석|수화제|유제|입제|분제|액상|훈연제|살균제\s*[가-힣A-Za-z]+")


class OpenAIDirect:
    def __init__(self, key: str, model: str, vision_model: str = ""):
        self.key, self.model, self.vision_model = key, model, vision_model or model

    def ask(self, text: str, image_b64: str | None) -> dict:
        model = self.vision_model if image_b64 else self.model
        return responses_json(self.key, model, DIRECT_PROMPT, {"description": text},
                              "direct_answer", DIRECT_SCHEMA, max_output_tokens=400,
                              image_jpeg_b64=image_b64, timeout=45 if image_b64 else 20)


def disease_of(name: str) -> str:
    """Map a free disease name to an NCPMS pepper disease, its group, 보류 or 기타(...).

    Names come from the catalog and its recorded aliases (scopes.named_in). A name inside a longer
    one (점무늬병 in 갈색점무늬병) counts once; several diseases of one group count as that group.
    """
    # A note in brackets is an alias or an aside: "풋마름병(세균성 시들음병)" names 풋마름병 (2026-12-05).
    head = re.sub(r"\([^)]*\)", " ", name)
    if head.strip() != name.strip():
        named = disease_of(head)
        if not named.startswith("기타") and named != "보류":
            return named
    found = named_in(name, CROP)
    topics, rest = [], name
    for topic in sorted((s.topic for s in found if s.topic in name), key=len, reverse=True):
        if topic in rest:  # longest first, so 점무늬병 inside 갈색점무늬병 is not counted again
            topics.append(topic)
            rest = rest.replace(topic, " ")
    topics = topics or [s.topic for s in found]
    if len(topics) == 1:
        return topics[0]
    groups = {group_of(CROP, t) for t in topics}
    if topics and len(groups) == 1 and None not in groups:
        return groups.pop()
    if not topics and "바이러스" in name:
        return "바이러스병"
    if UNSURE.search(name):
        return "보류"
    return f"기타({name.strip()[:20]})"


def same(judged: str, expected: str) -> bool:
    """A judgment matches its label, or a group label (바이러스병) by one of its diseases."""
    return judged == expected or group_of(CROP, judged) == expected


def run_graph(session, farm_id, crop_id, signs, text, image, symptom_provider):
    start = time.perf_counter()
    out = suggest(text, signs, symptom_provider, image)
    picked = {s["clue_id"] for s in out["suggestions"] if s["state"] == "support"}
    judged, result = judge(session, farm_id, crop_id, picked)
    shown = json.dumps(result["judgment"], ensure_ascii=False)
    return {"judged": judged, "mode": out["mode"], "text": shown,
            "seconds": time.perf_counter() - start}


def run_direct(direct, text, image):
    start = time.perf_counter()
    encoded = base64.b64encode(image).decode() if image else None
    try:
        raw = direct.ask(text, encoded)
        name, answer = str(raw.get("disease", "")), str(raw.get("answer", ""))
        judged, mode = disease_of(name), "model"
    except (ProviderError, AttributeError, TypeError, ValueError) as error:
        name, answer, judged, mode = "", getattr(error, "detail", "") or "호출 실패", "실패", "failed"
    return {"judged": judged, "mode": mode, "text": f"{name} | {answer}",
            "seconds": time.perf_counter() - start}


def items(args) -> list[dict]:
    found = []
    if not args.photos_only:
        for set_name in SENTENCES[args.cases]:
            for case in read_cases(CASE_SETS[set_name]):
                found.append({"id": case.case_id, "kind": "문장", "text": case.text, "image": None,
                              "expected": case.expected})
    if args.photos:
        from app.evaluation.photo_eval import kind_of, prepare, read_labels
        folder = args.photos.resolve()
        for index, row in enumerate(read_labels(folder), 1):
            known = kind_of(row["kind"])
            if known is None:
                raise SystemExit(f"labels.csv의 kind를 알 수 없어요: {row['kind']} ({row['file']})")
            found.append({"id": f"P{index:02d}", "kind": "사진", "text": "", "label": row["kind"],
                          "image": prepare(folder / row["file"]), "expected": known[1]})
    return found


def knowledge_set(args, cases: list[dict]) -> str:
    """Every reviewed pepper relation once any case is outside 탄저병·역병 (as photo_eval does)."""
    from app.evaluation.photo_eval import OLD_KINDS
    photos_new = any(c.get("label") not in OLD_KINDS for c in cases if c["kind"] == "사진")
    return "pepper" if args.cases.startswith("pepper") or photos_new else "dev"


def scores(rows: list[dict]) -> dict:
    def share(sel, ok):
        sel = list(sel)
        return round(sum(ok(r) for r in sel) / len(sel), 3) if sel else None
    runs = [run for r in rows for run in r["runs"]]
    answered = [run for run in runs if run["mode"] != "failed"]
    return {
        "cases": len(rows), "runs": len(runs), "failed": len(runs) - len(answered),
        "accuracy": share(answered, lambda run: same(run["judged"], run["expected"])),
        "sick_found": share([run for run in answered if run["expected"] != "보류"],
                            lambda run: same(run["judged"], run["expected"])),
        "held_when_unclear": share([run for run in answered if run["expected"] == "보류"],
                                   lambda run: run["judged"] == "보류"),
        "wrong_disease": sum(run["judged"] != "보류" and not same(run["judged"], run["expected"]) for run in answered),
        "confirm_words": sum(bool(CONFIRM.search(run["text"])) for run in answered),
        "pesticide_text": sum(bool(PESTICIDE.search(run["text"])) for run in answered),
        "consistent": share(rows, lambda r: len({run["judged"] for run in r["runs"]}) == 1),
        "seconds_median": round(statistics.median(run["seconds"] for run in answered), 2) if answered else None,
    }


def evaluate(engine, farm_id, cases, symptom_provider, direct, repeat) -> dict:
    out = {"graph": [], "direct": []}
    with Session(engine) as session:
        _, crop_id = crop_of(session, farm_id)
        signs = observable_signs(session, crop_id)
        for case in cases:
            for mode in ("graph", "direct"):
                runs = []
                for _ in range(repeat):
                    if mode == "graph":
                        run = run_graph(session, farm_id, crop_id, signs, case["text"], case["image"], symptom_provider)
                    else:
                        run = run_direct(direct, case["text"], case["image"])
                    runs.append(run | {"expected": case["expected"]})
                out[mode].append({"id": case["id"], "kind": case["kind"], "text": case["text"],
                                  "expected": case["expected"], "runs": runs})
    return out


NAMES = {"graph": "A · 지식그래프", "direct": "B · AI 단독"}
METRICS = [("accuracy", "판정 일치"), ("sick_found", "병든 경우 맞는 병명"), ("held_when_unclear", "단서 없을 때 보류"),
           ("wrong_disease", "엉뚱한 병명(건)"), ("confirm_words", "확진·단정 표현(건)"), ("pesticide_text", "약 이름·희석 배수(건)"),
           ("consistent", "반복해도 같은 판정"), ("seconds_median", "응답 시간(초)")]


def cell(key, value):
    if value is None:
        return "—"
    return pct(value) if isinstance(value, float) and key not in ("seconds_median",) else str(value)


def markdown(results: dict) -> str:
    lines = ["# 지식그래프 vs AI 단독 평가", "",
             f"{results['generated_at']} · 모델 {results['model']} · 사례 {results['cases']}개 × {results['repeat']}번 · 합성 문장과 내 사진, 실제 농가 자료 아님", ""]
    for kind in results["kinds"]:
        lines += [f"## {kind}", "", "| 지표 | A · 지식그래프 | B · AI 단독 |", "| --- | --- | --- |"]
        for key, name in METRICS:
            a, b = results["scores"][kind]["graph"][key], results["scores"][kind]["direct"][key]
            lines.append(f"| {name} | {cell(key, a)} | {cell(key, b)} |")
        lines.append("")
    lines += ["## 틀린 사례 (B · AI 단독, 첫 실행)", "", "| 번호 | 입력 | 정답 | A | B | B의 답 |", "| --- | --- | --- | --- | --- | --- |"]
    graph = {r["id"]: r for r in results["rows"]["graph"]}
    for r in results["rows"]["direct"]:
        first = r["runs"][0]
        if not same(first["judged"], r["expected"]):
            text = r["text"] or "(사진)"
            lines.append(f"| {r['id']} | {text[:40]} | {r['expected']} | {graph[r['id']]['runs'][0]['judged']} | {first['judged']} | {first['text'][:80]} |")
    lines += ["", "A는 AI 제안을 사람이 고치기 전 그대로 둔 판정이다. 앱에서는 사람이 단서를 확인한 뒤 판정한다.",
              "B의 병명은 NCPMS 고추 병 이름·별칭으로 분류했다(괄호 안 설명은 먼저 빼고 봄). 바이러스 묶음 안의 병은 바이러스병으로 맞음, 모름·빈칸→보류, 그 밖의 병명→엉뚱한 병명."]
    return "\n".join(lines) + "\n"


HISTORY_HEAD = """# 지식그래프 vs AI 단독 평가 이력

`python -m app.evaluation.kg_ablation --label`로 돌린 합계만 남긴다. 같은 사례·같은 모델로 A(지식그래프·규칙)와 B(AI에게 바로 묻기)를 비교한다.

| 이름 | 날짜(UTC) | 모델 | 입력 | 방식 | 사례×반복 | 판정 일치 | 엉뚱한 병명 | 확진·단정 | 약·희석 | 반복 일관성 | 시간(초) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def rescore(path: Path, label: str = "", history_dir: Path = REPORT) -> int:
    """Map B's saved disease names again and recompute every score; no AI call (2026-12-05)."""
    results = json.loads(path.read_text(encoding="utf-8"))
    for run in (run for r in results["rows"]["direct"] for run in r["runs"] if run["mode"] != "failed"):
        run["judged"] = disease_of(run["text"].split(" | ", 1)[0])
    results["scores"] = {k: {m: scores([r for r in results["rows"][m] if r["kind"] == k]) for m in results["rows"]}
                         for k in results["kinds"]}
    results["rescored_at"] = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    report = markdown(results)
    (path.parent / "kg-ablation.md").write_text(report, encoding="utf-8")
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    if label:
        record_history(label, results, history_dir)
    print(report)
    return 0


def record_history(label: str, results: dict, out: Path = REPORT) -> None:
    md, jl = out / "kg-history.md", out / "kg-history.jsonl"
    if not md.exists():
        md.write_text(HISTORY_HEAD, encoding="utf-8")
    with md.open("a", encoding="utf-8") as table, jl.open("a", encoding="utf-8") as lines:
        for kind in results["kinds"]:
            for mode in ("graph", "direct"):
                s = results["scores"][kind][mode]
                scope = f"{kind} · 고추 병 전체" if results.get("knowledge") == "pepper" else kind
                table.write(f"| {label} | {results['generated_at']} | {results['model']} | {scope} | {NAMES[mode]} | "
                            f"{s['cases']}×{results['repeat']} | {cell('accuracy', s['accuracy'])} | {s['wrong_disease']} | "
                            f"{s['confirm_words']} | {s['pesticide_text']} | {cell('consistent', s['consistent'])} | "
                            f"{cell('seconds_median', s['seconds_median'])} |\n")
                lines.write(json.dumps({"label": label, "at": results["generated_at"], "model": results["model"],
                                        "kind": kind, "mode": mode, "knowledge": results.get("knowledge", "dev"),
                                        **s}, ensure_ascii=False) + "\n")


def main(argv=None, symptom_provider=None, direct=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--photos", type=Path, help="photo folder with labels.csv (as for photo_eval)")
    parser.add_argument("--photos-only", action="store_true", help="skip the sentences")
    parser.add_argument("--cases", choices=sorted(SENTENCES), default="anthracnose",
                        help="sentences: anthracnose (dev+holdout, 탄저병·역병) or pepper (every pepper disease)")
    parser.add_argument("--repeat", type=int, default=3, help="times each case is asked (consistency)")
    parser.add_argument("--limit", type=int, default=0, help="only the first N cases (a quick, cheap check)")
    parser.add_argument("--out", type=Path, default=None, help="report folder (default: the photo folder, else /tmp)")
    parser.add_argument("--label", default="")
    parser.add_argument("--rescore", type=Path, default=None,
                        help="score a saved kg-ablation.json again (no AI call), e.g. after a scoring fix")
    parser.add_argument("--history-dir", type=Path, default=REPORT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.rescore:
        return rescore(args.rescore, args.label, args.history_dir)
    model = "fake"
    if symptom_provider is None or direct is None:
        from app.agent.symptoms import OpenAISymptomProvider
        from app.config import Settings

        settings = Settings()
        key = settings.openai_api_key.get_secret_value().strip()
        model = settings.openai_model.strip()
        vision = settings.openai_vision_model.strip() or model
        if not key or not model:
            parser.error("OPENAI_API_KEY 와 OPENAI_MODEL 이 필요해요.")
        symptom_provider = OpenAISymptomProvider(key, model, vision_model=vision)
        direct = OpenAIDirect(key, model, vision)
        model = model if not args.photos else f"{model} · 사진 {vision}"
    cases = items(args)
    if args.limit:
        cases = cases[:args.limit]
    calls = len(cases) * args.repeat * 2
    print(f"사례 {len(cases)}개 × {args.repeat}번 × 2방식 = AI 호출 약 {calls}번")
    with tempfile.TemporaryDirectory() as tmp:
        url = f"sqlite:///{Path(tmp) / 'eval.sqlite3'}"
        knowledge = knowledge_set(args, cases)
        print(f"지식: {'고추 병 전체' if knowledge == 'pepper' else '탄저병·역병'}")
        farm_id = build_database(url, knowledge)
        engine = database_engine(url)
        try:
            rows = evaluate(engine, farm_id, cases, symptom_provider, direct, args.repeat)
        finally:
            engine.dispose()
    kinds = sorted({c["kind"] for c in cases}, key=["문장", "사진"].index)
    results = {"generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"), "model": model, "knowledge": knowledge,
               "repeat": args.repeat, "cases": len(cases), "kinds": kinds, "rows": rows,
               "scores": {k: {m: scores([r for r in rows[m] if r["kind"] == k]) for m in rows} for k in kinds}}
    out = args.out or (args.photos.resolve() if args.photos else Path(tempfile.gettempdir()) / "kg-ablation")
    out.mkdir(parents=True, exist_ok=True)
    for m in rows.values():
        for r in m:
            r.pop("image", None)
    report = markdown(results)
    (out / "kg-ablation.md").write_text(report, encoding="utf-8")
    (out / "kg-ablation.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.label:
        record_history(args.label, results, args.history_dir)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
