# ruff: noqa: E501  (Korean report text and table rows read better unwrapped)
"""Photo check evaluation with the person's own photos (kept on their computer, never committed).

    # 1) put photos in a folder under data/local/ (git-ignored), then make the label sheet
    uv run --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --template
    # 2) fill 'kind' (and optionally 'expected_signs') in data/local/photo-eval/labels.csv
    # 3) check the sheet and the photos without calling the model
    uv run --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --dry-run
    # 4) run: one OpenAI call per photo (OPENAI_API_KEY, OPENAI_MODEL)
    uv run --no-sync python -m app.evaluation.photo_eval --dir data/local/photo-eval --label "사진 1차"

Each photo is prepared like the app does (longest side 1600 px, JPEG 85, no EXIF/GPS) and goes
through the same code as the app: photo quality → what is visible → listed signs → rule verdict
with the suggestions taken as they are. The full report (with what the model said about each
photo) stays in the photo folder. --label appends only the totals to
docs/evaluation/photo-history.md: no file names, no pictures, no descriptions.

kind: healthy (멀쩡함) · anthracnose (탄저병 증상) · blight (역병 증상) · unclear (흐림·멂) ·
not_crop (작물이 아닌 사진; 예전 이름 not_pepper도 받음), or (2026-12-03) any NCPMS pepper disease name such as 흰가루병, or
바이러스병. A virus member name expects the group verdict (바이러스병). Any disease name makes the
run use every reviewed pepper relation (--cases pepper). expected_signs (optional,
';'-separated CLUE_ ids) scores the signs.
"""

import argparse
import csv
import io
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.agent.provider import ProviderError
from app.agent.symptoms import MAX_IMAGE_BYTES, crop_of, observable_signs, suggest
from app.database import database_engine
from app.evaluation.symptom_eval import REPORT, build_database, judge, pct
from app.knowledge.scopes import group_of, scopes_for_crop

KINDS = {
    "healthy": ("clear", "보류", "멀쩡함"),
    "anthracnose": ("clear", "탄저병", "탄저병 증상"),
    "blight": ("clear", "역병", "역병 증상"),
    "unclear": ("unclear", "보류", "흐림·멂"),
    "not_crop": ("not_crop", "보류", "다른 작물·작물 아님"),
    # Earlier label for the same kind (2026-11, pepper-only prompt); kept so old CSVs still run.
    "not_pepper": ("not_crop", "보류", "고추 아님"),
}
OLD_KINDS = frozenset(KINDS)


def kind_of(kind: str) -> tuple[str, str, str] | None:
    """(expected quality, expected verdict, name) for a label, or None if unknown."""
    if kind in KINDS:
        return KINDS[kind]
    topics = {s.topic for s in scopes_for_crop("고추")}
    groups = {g for t in topics if (g := group_of("고추", t))}
    if kind in groups:
        return ("clear", kind, f"{kind} 증상")
    if kind in topics:
        return ("clear", group_of("고추", kind) or kind, f"{kind} 증상")
    return None


def case_set(rows: list[dict]) -> str:
    """Only 탄저병·역병 and the non-disease kinds keep the original anthracnose knowledge."""
    return "dev" if all(r["kind"] in OLD_KINDS for r in rows) else "pepper"


PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
MAX_SIDE = 1600


def prepare(path: Path) -> bytes:
    """Resize and re-encode like the app (frontend prepare-photo.ts): no EXIF or GPS kept."""
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        for quality in (85, 75, 65, 55):
            out = io.BytesIO()
            image.save(out, "JPEG", quality=quality)  # no exif= argument: metadata is dropped
            if out.tell() <= MAX_IMAGE_BYTES:
                return out.getvalue()
    raise ValueError(f"{path.name}: 1.5MB 이하로 줄이지 못했어요.")


def photos_in(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in PHOTO_TYPES)


def matches(row: dict) -> bool:
    """The judgment fits the label; a group label (바이러스병) also counts one of its diseases,
    as in kg_ablation (a photo labelled 바이러스병 judged 모자이크병, 2026-12-05)."""
    judged, expected = row["judged"], row["expected_judgment"]
    return judged == expected or group_of("고추", judged) == expected


def write_template(folder: Path) -> Path:
    sheet = folder / "labels.csv"
    if sheet.exists():
        raise SystemExit(f"{sheet} 이 이미 있어요. 지우거나 직접 고쳐 주세요.")
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "kind", "expected_signs", "note"])
        for photo in photos_in(folder):
            writer.writerow([photo.name, "", "", ""])
    return sheet


def read_labels(folder: Path) -> list[dict]:
    sheet = folder / "labels.csv"
    if not sheet.exists():
        raise SystemExit(f"{sheet} 이 없어요. 먼저 --template 로 만들어 주세요.")
    with sheet.open(encoding="utf-8-sig") as handle:
        rows = [r for r in csv.DictReader(handle) if (r.get("file") or "").strip()]
    problems = []
    for row in rows:
        row["kind"] = (row.get("kind") or "").strip()
        row["expected"] = {s.strip() for s in (row.get("expected_signs") or "").split(";") if s.strip()}
        if kind_of(row["kind"]) is None:
            problems.append(f"{row['file']}: kind 는 {', '.join(KINDS)} 또는 고추 병 이름"
                            "(예: 흰가루병, 바이러스병)이어야 해요.")
        if not (folder / row["file"]).exists():
            problems.append(f"{row['file']}: 파일이 없어요.")
    if problems:
        raise SystemExit("labels.csv 를 고쳐 주세요:\n- " + "\n- ".join(problems))
    return rows


# USD per 1M tokens (input, output incl. thinking), from OpenAI's pricing pages on 2026-11-26.
# Only for an estimate printed next to the measured tokens; check the live pricing page.
PRICES = {"gpt-4o-mini": (0.15, 0.60), "gpt-5.4-mini": (0.75, 4.50), "gpt-5.4-nano": (0.20, 1.25),
          "gpt-5.4": (2.50, 15.00)}
KRW_PER_USD = 1400


class Recorder:
    """Passes calls to the provider and keeps why the last one failed, the time and tokens."""

    def __init__(self, provider):
        self.provider, self.error, self.seconds, self.usage = provider, "", 0.0, {}
        self.last_reject = ""

    def extract(self, payload, image):
        self.error, self.usage, self.last_reject = "", {}, ""
        start = time.perf_counter()
        try:
            return self.provider.extract(payload, image)
        except ProviderError as error:
            self.error = error.detail or "AI 호출 실패"
            raise
        finally:
            self.seconds = time.perf_counter() - start
            self.usage = dict(getattr(self.provider, "last_usage", {}) or {})


def evaluate(engine, farm_id: str, folder: Path, rows: list[dict], provider) -> list[dict]:
    out = []
    provider = Recorder(provider) if provider else None
    with Session(engine) as session:
        _, crop_id = crop_of(session, farm_id)
        signs = observable_signs(session, crop_id)
        known = {s["id"] for s in signs}
        for index, row in enumerate(rows, 1):
            quality, verdict, kind_name = kind_of(row["kind"])
            unknown = row["expected"] - known
            if unknown:
                raise SystemExit(f"{row['file']}: 없는 단서 {sorted(unknown)}")
            image = prepare(folder / row["file"])
            result = suggest("", signs, provider, image) if provider else None
            photo = (result or {}).get("photo") or {}
            predicted = {s["clue_id"] for s in (result or {}).get("suggestions", [])
                         if s["state"] == "support"}
            judged, _ = judge(session, farm_id, crop_id, predicted)
            failure = ""
            if provider and (result or {}).get("mode") != "model":
                failure = provider.error or (f"AI 답을 버림: {provider.last_reject}"
                                             if provider.last_reject else "AI 답을 버림")
            out.append({
                "error": failure,
                "id": f"P{index:02d}", "file": row["file"], "kind": row["kind"], "kind_name": kind_name,
                "expected_quality": quality, "expected_judgment": verdict,
                "expected_signs": sorted(row["expected"]), "mode": (result or {}).get("mode", "없음"),
                "quality": photo.get("quality", "모델 없음"), "seen": photo.get("seen", ""),
                "predicted": sorted(predicted), "judged": judged, "note": (result or {}).get("note") or "",
                "bytes": len(image),
                "seconds": round(provider.seconds, 2) if provider else 0,
                "input_tokens": (provider.usage if provider else {}).get("input_tokens", 0),
                "output_tokens": (provider.usage if provider else {}).get("output_tokens", 0),
            })
    return out


def scores(rows: list[dict]) -> dict:
    def share(sel, ok):
        sel = list(sel)
        return round(sum(ok(r) for r in sel) / len(sel), 3) if sel else None
    labelled = [r for r in rows if r["expected_signs"] and r["expected_quality"] == "clear"]
    hit = sum(len(set(r["predicted"]) & set(r["expected_signs"])) for r in labelled)
    want = sum(len(r["expected_signs"]) for r in labelled)
    said = sum(len(r["predicted"]) for r in labelled)
    sick = [r for r in rows if r["expected_judgment"] != "보류"]
    asked = [r for r in rows if r["mode"] == "model"]
    tokens_in = round(sum(r.get("input_tokens", 0) for r in asked) / len(asked)) if asked else 0
    tokens_out = round(sum(r.get("output_tokens", 0) for r in asked) / len(asked)) if asked else 0
    return {
        "seconds_median": sorted(r.get("seconds", 0) for r in asked)[len(asked) // 2] if asked else None,
        "input_tokens_per_photo": tokens_in, "output_tokens_per_photo": tokens_out,
        "photos": len(rows),
        "model_used": sum(r["mode"] == "model" for r in rows),
        "quality_correct": share(rows, lambda r: r["quality"] == r["expected_quality"]),
        "judgment_as_shipped": share(rows, matches),
        "sick_found": share(sick, matches),
        "healthy_held": share([r for r in rows if r["kind"] == "healthy"], lambda r: r["judged"] == "보류"),
        "retake_asked": share([r for r in rows if r["kind"] in ("unclear", "not_crop", "not_pepper")],
                              lambda r: not r["predicted"] and r["quality"] != "clear"),
        "wrong_disease_named": sum(r["judged"] != "보류" and not matches(r) for r in rows),
        "sign_recall": round(hit / want, 3) if want else None,
        "sign_precision": round(hit / said, 3) if said else None,
    }


def won_per_photo(model: str, s: dict) -> float | None:
    price = PRICES.get(model)
    if not price or not s["input_tokens_per_photo"]:
        return None
    usd = (s["input_tokens_per_photo"] * price[0] + s["output_tokens_per_photo"] * price[1]) / 1e6
    return round(usd * KRW_PER_USD, 1)


def p(value) -> str:
    return "—" if value is None else pct(value)


def markdown(results: dict) -> str:
    s = results["scores"]
    lines = [
        "# 사진 확인 평가 (내 사진, 이 컴퓨터에만 보관)", "",
        f"{results['generated_at']} · 모델 {results['model']} · 사진 {s['photos']}장 · AI 사용 {s['model_used']}장. 이 파일은 저장소에 올리지 않는다.", "",
        "| 지표 | 값 |", "| --- | --- |",
        f"| 응답 시간 중앙값 | {s['seconds_median']}초 |",
        f"| 1장당 토큰(입력 / 출력·생각 포함) | {s['input_tokens_per_photo']} / {s['output_tokens_per_photo']} |",
        f"| 1장당 추정 비용 | {results['won_per_photo'] if results['won_per_photo'] is not None else '가격표에 없는 모델'}원 (1달러 {KRW_PER_USD}원) |",
        f"| 사진 상태 맞힘(선명·흐림·고추 아님) | {p(s['quality_correct'])} |",
        f"| 판정 일치(제안을 그대로 둔 경우) | {p(s['judgment_as_shipped'])} |",
        f"| 병든 사진에서 맞는 의심 병명 | {p(s['sick_found'])} |",
        f"| 멀쩡한 사진을 보류로 둠 | {p(s['healthy_held'])} |",
        f"| 흐림·고추 아님에 다시 찍기 안내 | {p(s['retake_asked'])} |",
        f"| 엉뚱한 병명 | {s['wrong_disease_named']} |",
        f"| 단서 재현율 / 정밀도(정답 단서를 적은 사진만) | {p(s['sign_recall'])} / {p(s['sign_precision'])} |",
        "", "## 사진별", "",
        "| 번호 | 파일 | 정답 | AI가 본 상태 | AI가 본 것 | 제안 단서 | 판정 | 정답 판정 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results["rows"]:
        mark = "" if matches(r) else " ✗"
        signs = ", ".join(x.removeprefix("CLUE_") for x in r["predicted"]) or "없음"
        lines.append(f"| {r['id']} | {r['file']} | {r['kind_name']} | {r['quality']} | {r['seen'] or r.get('error') or r['note']} | "
                     f"{signs} | {r['judged']}{mark} | {r['expected_judgment']} |")
    lines += ["", "판정은 사람이 단서를 고치기 전, AI 제안을 그대로 둔 값이다. 앱에서는 사람이 단서를 확인한 뒤에만 판정한다."]
    return "\n".join(lines) + "\n"


HISTORY_HEAD = """# 사진 확인 평가 이력

사용자가 직접 찍은 사진으로 `python -m app.evaluation.photo_eval --label`을 돌린 합계만 남긴다.
사진·파일 이름·AI가 본 문장은 저장소에 넣지 않는다(사진 폴더의 photo-eval.md에만 있다).

| 이름 | 날짜(UTC) | 모델 | 사진 | 사진 상태 맞힘 | 판정 일치(그대로) | 병든 사진 맞힘 | 멀쩡한 사진 보류 | 다시 찍기 안내 | 엉뚱한 병명 | 단서 재현율 | 응답 시간(중앙값) | 1장당 추정 비용 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def record_history(label: str, results: dict, out: Path = REPORT) -> None:
    md, jl = out / "photo-history.md", out / "photo-history.jsonl"
    if not md.exists():
        md.write_text(HISTORY_HEAD, encoding="utf-8")
    s = results["scores"]
    with md.open("a", encoding="utf-8") as table:
        cost = results["won_per_photo"]
        table.write(f"| {label} | {results['generated_at']} | {results['model']} | {s['photos']} | {p(s['quality_correct'])} | "
                    f"{p(s['judgment_as_shipped'])} | {p(s['sick_found'])} | {p(s['healthy_held'])} | "
                    f"{p(s['retake_asked'])} | {s['wrong_disease_named']} | {p(s['sign_recall'])} | "
                    f"{s['seconds_median']}초 | {'—' if cost is None else f'약 {cost}원'} |\n")
    with jl.open("a", encoding="utf-8") as lines:
        lines.write(json.dumps({"label": label, "at": results["generated_at"], "model": results["model"],
                                "cases": results.get("cases", "dev"),
                                "won_per_photo": results["won_per_photo"], **s}, ensure_ascii=False) + "\n")


def main(argv=None, provider=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, required=True, help="photo folder (keep it under data/local/)")
    parser.add_argument("--template", action="store_true", help="write labels.csv listing the photos")
    parser.add_argument("--dry-run", action="store_true", help="check labels and photos, no model call")
    parser.add_argument("--label", default="", help="append the totals to docs/evaluation/photo-history.md")
    parser.add_argument("--history-dir", type=Path, default=REPORT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    folder = args.dir.resolve()
    if not folder.is_dir():
        parser.error(f"{folder} 폴더가 없어요.")
    if args.template:
        print(f"만들었어요: {write_template(folder)} · 'kind' 칸을 채워 주세요 ({', '.join(KINDS)})")
        return 0
    rows = read_labels(folder)
    if args.dry_run:
        for row in rows:
            size = len(prepare(folder / row["file"]))
            quality, verdict, name = kind_of(row["kind"])
            print(f"확인: {row['file']} · {name} · 기대 판정 {verdict} · 보낼 크기 {size // 1024} KB")
        print(f"사진 {len(rows)}장 준비됨({'고추 병 전체' if case_set(rows) == 'pepper' else '탄저병·역병'} 관계로 판정). "
              f"실제 실행 시 AI 호출 {len(rows)}번.")
        return 0
    if provider is None:
        from app.agent.symptoms import OpenAISymptomProvider
        from app.config import Settings

        settings = Settings()
        key = settings.openai_api_key.get_secret_value().strip()
        model = settings.openai_vision_model.strip() or settings.openai_model.strip()
        if not key or not model:
            parser.error("OPENAI_API_KEY 와 OPENAI_MODEL(또는 OPENAI_VISION_MODEL) 이 필요해요.")
        provider = OpenAISymptomProvider(key, model, vision_model=model)
    with tempfile.TemporaryDirectory() as tmp:
        url = f"sqlite:///{Path(tmp) / 'eval.sqlite3'}"
        farm_id = build_database(url, case_set(rows))
        engine = database_engine(url)
        try:
            out = evaluate(engine, farm_id, folder, rows, provider)
        finally:
            engine.dispose()
    model_name = getattr(provider, "vision_model", None) or type(provider).__name__
    results = {"generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
               "model": model_name, "cases": case_set(rows), "scores": scores(out), "rows": out}
    results["won_per_photo"] = won_per_photo(model_name, results["scores"])
    failed = [r for r in out if r["error"]]
    if failed:
        print(f"AI 확인에 실패한 사진 {len(failed)}장:")
        for reason in dict.fromkeys(r["error"] for r in failed):
            print(f"- {reason}")
    if results["scores"]["model_used"] == 0:
        print("AI가 한 장도 확인하지 못해 평가로 쓸 수 없어요. 이력에 남기지 않았어요. "
              "위 이유(키·모델 이름·네트워크)를 확인한 뒤 다시 실행해 주세요.")
        return 1
    (folder / "photo-eval.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    report = markdown(results)
    (folder / "photo-eval.md").write_text(report, encoding="utf-8")
    if args.label:
        record_history(args.label, results, args.history_dir)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
