"""Keep official pepper anthracnose text as source-linked passages for reading only.

Loading text here does not review it. Passages stay outside reviewed relations, candidate
ranking, reviewed-action lookup and LLM tool input until a person reviews a relation through
the existing knowledge review path.
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.checklists import aware, plain
from app.config import Settings
from app.database import database_engine
from app.demo_registry import is_seeded, seeded
from app.knowledge.actions import PESTICIDE_LOOKUP_URL
from app.knowledge.models import passages, reference_sources, sources
from app.knowledge.scopes import find_scope
from app.refresh import latest_batch

FORMAT = "fields-clue-official-passages/1"
MAX_FILE_BYTES = 2_000_000
MAX_PASSAGE_CHARS = 20_000
NCPMS_URL = "https://ncpms.rda.go.kr/npmsAPI/service"
# Service endpoints identify where text came from but return errors without a key.
# They are shown as text, never as links for people to open.
API_ENDPOINTS = frozenset({NCPMS_URL})
NCPMS_PUBLISHER = "농촌진흥청 국가농작물병해충관리시스템(NCPMS)"
NCPMS_TITLE = "NCPMS 병 상세정보(SVC05) · 고추 탄저병 · sickKey D00000195"
# Only descriptive fields are taken. Chemical-control fields are left for the official
# pesticide registry and product label, so pesticide text is never copied in bulk.
NCPMS_FIELDS = (
    ("symptoms", "증상"),
    ("developmentCondition", "발생생태"),
    ("preventionMethod", "방제방법"),
)
SYNTHETIC_HOSTS = ("example.invalid", "example.com", "example.org", "example.net", "localhost")
SECRET_PARAMS = re.compile(r"(?i)(service_?key|api_?key|apikey|token|password|secret)=")
NOTICE = (
    "공식 원문 참고 열람입니다. 전문가 검토 전 자료이며 병명 확정·위험 판단·조치 추천의 "
    "근거로 사용하지 않아요. 약제는 농약 등록 정보와 제품 라벨에서 확인하세요."
)
NOT_FOUND = "근거 없음: 적재된 공식 원문에서 일치하는 문단을 찾지 못했어요."
EMPTY = "아직 적재된 공식 원문이 없어요. 관리자가 출처를 확인한 뒤 적재합니다."

SourceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,72}$")]
Text160 = Annotated[str, Field(min_length=1, max_length=160)]


class LoadError(ValueError):
    """Operator-safe message; never includes database URLs or credentials."""


class PassageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    locator: Annotated[str, Field(min_length=1, max_length=240)]
    text: Annotated[str, Field(min_length=1, max_length=MAX_PASSAGE_CHARS)]


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: SourceId
    title: Annotated[str, Field(min_length=1, max_length=240)]
    url: HttpUrl
    publisher: Text160
    license: Text160
    license_status: Literal["confirmed", "unconfirmed"]
    crop: Annotated[str, Field(min_length=1, max_length=20)]
    topic: Annotated[str, Field(min_length=1, max_length=40)]
    acquisition: Literal["saved_copy", "web_capture", "file_download", "api_response"]
    acquisition_note: Annotated[str, Field(min_length=1, max_length=1000)]
    collected_at: AwareDatetime | None
    source_date: Annotated[str, Field(min_length=1, max_length=80)] | None


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["fields-clue-official-passages/1"]
    source: SourceIn
    passages: Annotated[list[PassageIn], Field(min_length=1, max_length=500)]


def checked(manifest: Manifest) -> Manifest:
    if find_scope(manifest.source.crop, manifest.source.topic) is None:
        raise LoadError(
            "분석 범위(작물·병)에 등록되지 않은 원문입니다. scopes.py를 먼저 확인하세요."
        )
    url = manifest.source.url
    host = (url.host or "").lower()
    if url.username or url.password or SECRET_PARAMS.search(str(url)):
        raise LoadError("출처 URL에 인증정보나 키 매개변수를 넣을 수 없습니다.")
    if any(host == item or host.endswith("." + item) for item in SYNTHETIC_HOSTS):
        raise LoadError("합성·예시 주소는 공식 원문 출처로 적재할 수 없습니다.")
    if manifest.source.collected_at and manifest.source.collected_at > datetime.now(UTC):
        raise LoadError("수집 시각이 현재보다 미래입니다.")
    locators = [item.locator.strip() for item in manifest.passages]
    if len(set(locators)) != len(locators):
        raise LoadError("문단 위치(locator)가 중복됩니다.")
    for item in manifest.passages:
        if not item.text.strip() or SECRET_PARAMS.search(item.text):
            raise LoadError(f"문단 '{item.locator}'이 비어 있거나 키 형식 문자열을 포함합니다.")
    return manifest


def read_manifest(path: Path) -> Manifest:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise LoadError("원문 파일을 읽지 못했습니다. 경로를 확인하세요.") from None
    if len(raw) > MAX_FILE_BYTES:
        raise LoadError("원문 파일이 2MB를 넘습니다.")
    try:
        return checked(Manifest.model_validate_json(raw.decode("utf-8-sig")))
    except UnicodeError:
        raise LoadError("원문 파일은 UTF-8이어야 합니다.") from None
    except ValidationError as error:
        fields = ", ".join(".".join(str(part) for part in item["loc"]) for item in error.errors())
        raise LoadError(f"원문 파일의 형식이 계약과 다릅니다. 항목: {fields}") from None


def content_digest(manifest: Manifest) -> str:
    body = {
        "url": str(manifest.source.url),
        "passages": [[item.locator.strip(), item.text.strip()] for item in manifest.passages],
    }
    encoded = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def passage_id(source_id: str, ordinal: int) -> str:
    return f"{source_id}-P{ordinal:03d}"


def stored_matches(connection: Connection, manifest: Manifest, digest: str) -> bool:
    source = manifest.source
    stored = connection.execute(
        select(
            sources.c.title,
            sources.c.url,
            sources.c.publisher,
            sources.c.license,
            reference_sources.c.license_status,
            reference_sources.c.crop,
            reference_sources.c.topic,
            reference_sources.c.acquisition,
            reference_sources.c.acquisition_note,
            reference_sources.c.source_date,
            reference_sources.c.content_sha256,
            reference_sources.c.collected_at.label("original_collected_at"),
        )
        .join(reference_sources, reference_sources.c.source_id == sources.c.id)
        .where(sources.c.id == source.id)
    ).mappings().one_or_none()
    if stored is None:
        return False
    raw = stored["original_collected_at"]
    collected = aware(raw) if raw else None
    expected = {
        "title": source.title,
        "url": str(source.url),
        "publisher": source.publisher,
        "license": source.license,
        "license_status": source.license_status,
        "crop": source.crop,
        "topic": source.topic,
        "acquisition": source.acquisition,
        "acquisition_note": source.acquisition_note,
        "source_date": source.source_date,
        "content_sha256": digest,
    }
    return all(stored[key] == value for key, value in expected.items()) and collected == (
        source.collected_at.astimezone(UTC) if source.collected_at else None
    )


def load(engine, manifest: Manifest, now: datetime | None = None) -> dict:
    """Insert one source atomically; identical reloads are no-ops, changes need a new ID."""
    manifest = checked(manifest)
    now = now or datetime.now(UTC)
    source = manifest.source
    digest = content_digest(manifest)
    # SQLite drops offsets, so every stored time is normalized to UTC first.
    collected_at = source.collected_at.astimezone(UTC) if source.collected_at else None
    with engine.begin() as connection:
        if is_seeded(connection, "kb_sources", source.id):
            raise LoadError("합성 데모가 소유한 출처 ID입니다. 다른 ID를 사용하세요.")
        exists = connection.scalar(select(sources.c.id).where(sources.c.id == source.id))
        if exists is not None:
            if stored_matches(connection, manifest, digest):
                return {"status": "unchanged", "source_id": source.id, "passages": 0}
            raise LoadError(
                "같은 출처 ID에 다른 내용·메타데이터가 이미 있습니다. 기존 문단은 바꾸지 않으므로 "
                "새 ID(예: _v2)로 적재하세요."
            )
        duplicate = connection.scalar(
            select(reference_sources.c.source_id).where(
                reference_sources.c.content_sha256 == digest
            )
        )
        if duplicate is not None:
            raise LoadError(f"같은 원문이 이미 '{duplicate}' ID로 적재되어 있습니다.")
        connection.execute(
            sources.insert().values(
                id=source.id,
                title=source.title,
                url=str(source.url),
                publisher=source.publisher,
                # The source date is kept verbatim in source_date; it is not parsed or guessed.
                published_at=None,
                # kb_sources requires a value: known retrieval time, otherwise the load time.
                # kb_reference_sources.collected_at keeps NULL for an unknown retrieval time.
                collected_at=collected_at or now,
                license=source.license,
            )
        )
        for ordinal, item in enumerate(manifest.passages, start=1):
            connection.execute(
                passages.insert().values(
                    id=passage_id(source.id, ordinal),
                    source_id=source.id,
                    ordinal=ordinal,
                    text=item.text.strip(),
                    locator=item.locator.strip(),
                )
            )
        connection.execute(
            reference_sources.insert().values(
                source_id=source.id,
                crop=source.crop,
                topic=source.topic,
                acquisition=source.acquisition,
                acquisition_note=source.acquisition_note,
                collected_at=collected_at,
                source_date=source.source_date,
                license_status=source.license_status,
                content_sha256=digest,
                loaded_at=now,
            )
        )
    return {"status": "loaded", "source_id": source.id, "passages": len(manifest.passages)}


def paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n\s*\n", text) if re.search(r"\n\s*\n", text) else text.split("\n")
    return [block.strip() for block in blocks if block.strip()]


def ncpms_manifest(
    texts: dict[str, str], acquisition: str, note: str, collected_at: datetime | None
) -> Manifest:
    items = []
    for field, label in NCPMS_FIELDS:
        if field not in texts:
            continue
        for index, block in enumerate(paragraphs(texts[field]), start=1):
            items.append(
                {"locator": f"SVC05 sickKey D00000195 · {label}({field}) · 문단 {index}",
                 "text": block}
            )
    if not items:
        raise LoadError("NCPMS 증상·발생생태·방제방법 본문을 찾지 못했습니다.")
    draft = {
        "format": FORMAT,
        "source": {
            "id": "NCPMS-D00000195-PENDING",
            "title": NCPMS_TITLE,
            "url": NCPMS_URL,
            "publisher": NCPMS_PUBLISHER,
            "license": "이용 조건 미확인 · 운영자 확인 필요",
            "license_status": "unconfirmed",
            "crop": "고추",
            "topic": "탄저병",
            "acquisition": acquisition,
            "acquisition_note": note,
            "collected_at": collected_at.isoformat() if collected_at else None,
            "source_date": None,
        },
        "passages": items,
    }
    manifest = Manifest.model_validate(draft)
    manifest.source.id = f"NCPMS-D00000195-{content_digest(manifest)[:12]}"
    return checked(manifest)


def from_ncpms_file(path: Path) -> Manifest:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        data = json.loads(raw.decode("utf-8-sig"))
        service = data["service"]
        if (
            len(raw) > MAX_FILE_BYTES
            or service["cropName"] != "고추"
            or service["sickNameKor"] != "탄저병"
            or service.get("sickKey", "D00000195") != "D00000195"
        ):
            raise ValueError
        texts = {
            field: plain(service[field])
            for field, _ in NCPMS_FIELDS
            if isinstance(service.get(field), str) and service[field].strip()
        }
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        raise LoadError("NCPMS 고추 탄저병 상세 JSON을 확인하지 못했습니다.") from None
    note = (
        "운영자가 이전에 확보한 NCPMS 상세 JSON에서 증상·발생생태·방제방법 필드만 옮김. "
        "HTML 태그를 제거한 텍스트이며 원 수집 시각은 확인되지 않음. 최신 수집 아님."
    )
    return ncpms_manifest(texts, "saved_copy", note, None)


def from_checklist(engine, farm_id: str) -> Manifest:
    with Session(engine) as session:
        if is_seeded(session.connection(), "farms", farm_id):
            raise LoadError("합성 데모 밭이 아닌 원본 밭의 ID를 사용하세요.")
        batch = latest_batch(session, farm_id)
        if batch is None:
            raise LoadError("해당 밭에 저장된 점검표가 없습니다.")
        texts, modes, collected = {}, set(), []
        for item in batch.payload.get("items", []):
            evidence = item.get("evidence") or {}
            if evidence.get("source") != "NCPMS" or evidence.get("sick_key") != "D00000195":
                continue
            field, text = evidence.get("field"), evidence.get("text")
            if field in dict(NCPMS_FIELDS) and isinstance(text, str) and text.strip():
                if texts.setdefault(field, text) != text:
                    raise LoadError("점검표 안에서 같은 NCPMS 필드의 본문이 서로 다릅니다.")
            modes.add(evidence.get("source_mode"))
            if evidence.get("source_mode") == "ncpms_api" and evidence.get("collected_at_kst"):
                collected.append(datetime.fromisoformat(evidence["collected_at_kst"]))
    if modes == {"ncpms_api"} and collected:
        acquisition, when = "api_response", min(collected)
        note = (
            "저장된 점검표의 NCPMS API 응답 본문(증상·발생생태)을 옮김. "
            "HTML 태그를 제거한 텍스트. 수집 시각은 점검표 기록 기준."
        )
    else:
        acquisition, when = "saved_copy", None
        note = (
            "저장된 점검표에 들어 있는 NCPMS 상세 본문(증상·발생생태)을 옮김. 이전에 확보한 "
            "본문을 가져온 자료로 원 수집 시각은 확인되지 않음. HTML 태그를 제거한 텍스트이며 "
            "최신 수집 아님."
        )
    return ncpms_manifest(texts, acquisition, note, when)


def _tokens(query: str) -> list[str]:
    words = re.findall(r"[0-9A-Za-z가-힣]+", query.lower())
    return list(dict.fromkeys(word for word in words if len(word) >= 2))[:10]


def search_references(
    connection: Connection,
    query: str = "",
    limit: int = 20,
    crop: str = "고추",
    topic: str = "탄저병",
) -> dict:
    """Rank loaded official passages by matching query tokens; synthetic rows never appear."""
    statement = (
        select(
            passages.c.id.label("passage_id"),
            passages.c.ordinal,
            passages.c.locator,
            passages.c.text,
            sources.c.id.label("source_id"),
            sources.c.title,
            sources.c.url,
            sources.c.publisher,
            sources.c.license,
            reference_sources.c.license_status,
            reference_sources.c.acquisition,
            reference_sources.c.acquisition_note,
            reference_sources.c.collected_at,
            reference_sources.c.source_date,
            reference_sources.c.loaded_at,
        )
        .select_from(passages)
        .join(sources, sources.c.id == passages.c.source_id)
        .join(reference_sources, reference_sources.c.source_id == sources.c.id)
        .where(
            reference_sources.c.crop == crop,
            reference_sources.c.topic == topic,
            ~seeded("kb_sources", sources.c.id),
            ~seeded("kb_passages", passages.c.id),
        )
        .order_by(sources.c.id, passages.c.ordinal)
    )
    rows = list(connection.execute(statement).mappings())
    base = {
        "query": query.strip(),
        "kind": "official_reference",
        "reviewed": False,
        "notice": NOTICE,
        "pesticide_lookup_url": PESTICIDE_LOOKUP_URL,
    }
    if not rows:
        return base | {"status": "empty", "message": EMPTY, "total": 0, "results": []}
    terms = _tokens(query)
    scored = []
    for row in rows:
        text = row["text"].lower() + " " + row["locator"].lower()
        score = sum(term in text for term in terms)
        if terms and score == 0:
            continue
        scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], item[1]["source_id"], item[1]["ordinal"]))
    if not scored:
        return base | {"status": "not_found", "message": NOT_FOUND, "total": 0, "results": []}
    results = [
        {
            "passage_id": row["passage_id"],
            "ordinal": row["ordinal"],
            "locator": row["locator"],
            "text": row["text"],
            "score": score,
            "source": {
                "id": row["source_id"],
                "title": row["title"],
                "url": row["url"],
                "browsable": row["url"] not in API_ENDPOINTS,
                "publisher": row["publisher"],
                "license": row["license"],
                "license_status": row["license_status"],
                "acquisition": row["acquisition"],
                "acquisition_note": row["acquisition_note"],
                "collected_at": aware(row["collected_at"]).isoformat()
                if row["collected_at"]
                else None,
                "source_date": row["source_date"],
                "loaded_at": aware(row["loaded_at"]).isoformat(),
            },
        }
        for score, row in scored[:limit]
    ]
    return base | {"status": "found", "message": "", "total": len(scored), "results": results}


def summary(connection: Connection) -> list[dict]:
    counts = (
        select(passages.c.source_id, func.count().label("passages"))
        .group_by(passages.c.source_id)
        .subquery()
    )
    rows = connection.execute(
        select(
            reference_sources.c.source_id,
            sources.c.title,
            sources.c.url,
            reference_sources.c.acquisition,
            reference_sources.c.collected_at,
            reference_sources.c.source_date,
            reference_sources.c.license_status,
            counts.c.passages,
        )
        .join(sources, sources.c.id == reference_sources.c.source_id)
        .join(counts, counts.c.source_id == sources.c.id)
        .order_by(reference_sources.c.source_id)
    ).mappings()
    return [
        {
            **row,
            "collected_at": aware(row["collected_at"]).isoformat() if row["collected_at"] else None,
        }
        for row in rows
    ]


def write_manifest(manifest: Manifest, out: Path | None) -> None:
    text = json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"
    if out is None:
        sys.stdout.write(text)
        return
    if out.exists():
        raise LoadError("출력 파일이 이미 있습니다. 덮어쓰지 않습니다.")
    out.write_text(text, encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    extract_checklist = commands.add_parser(
        "extract-checklist", help="저장된 점검표의 NCPMS 본문으로 검토용 원문 파일 만들기"
    )
    extract_checklist.add_argument("--farm-id", required=True)
    extract_checklist.add_argument("--out", type=Path)
    extract_ncpms = commands.add_parser("extract-ncpms", help="확보한 NCPMS 상세 JSON 변환")
    extract_ncpms.add_argument("path", type=Path)
    extract_ncpms.add_argument("--out", type=Path)
    loader = commands.add_parser("load", help="검토한 원문 파일 적재")
    loader.add_argument("path", type=Path)
    commands.add_parser("list", help="적재된 공식 원문 출처 보기")
    args = parser.parse_args(argv)

    engine = None
    try:
        if args.command == "extract-ncpms":
            write_manifest(from_ncpms_file(args.path), args.out)
            return 0
        engine = database_engine(Settings().database_url)
        if args.command == "extract-checklist":
            write_manifest(from_checklist(engine, args.farm_id), args.out)
        elif args.command == "load":
            print(json.dumps(load(engine, read_manifest(args.path)), ensure_ascii=False))
        else:
            with engine.connect() as connection:
                print(json.dumps(summary(connection), ensure_ascii=False, indent=2, default=str))
    except LoadError as error:
        print(str(error), file=sys.stderr)
        return 1
    except IntegrityError:
        print("DB 제약으로 적재를 취소했습니다. 같은 ID·내용이 있는지 확인하세요.", file=sys.stderr)
        return 1
    except (OSError, SQLAlchemyError):
        print("실패했습니다. 마이그레이션(0011)과 DB 연결을 확인하세요.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
