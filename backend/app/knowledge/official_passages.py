"""Keep official pepper anthracnose text as source-linked passages for reading only.

Loading text here does not review it. Passages stay outside reviewed relations, candidate
ranking, reviewed-action lookup and LLM tool input until a person reviews a relation through
the existing knowledge review path.
"""

import argparse
import csv
import hashlib
import html
import io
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


def checked(manifest: Manifest, require_scope: bool = True) -> Manifest:
    """Contract checks. `require_scope=False` only for files written for review, never for load."""
    if require_scope and find_scope(manifest.source.crop, manifest.source.topic) is None:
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
    texts: dict[str, str], acquisition: str, note: str, collected_at: datetime | None,
    crop: str = "고추", topic: str = "탄저병", sick_key: str = "D00000195",
    require_scope: bool = True,
) -> Manifest:
    items = []
    for field, label in NCPMS_FIELDS:
        if field not in texts:
            continue
        for index, block in enumerate(paragraphs(texts[field]), start=1):
            items.append(
                {"locator": f"SVC05 sickKey {sick_key} · {label}({field}) · 문단 {index}",
                 "text": block}
            )
    if not items:
        raise LoadError("NCPMS 증상·발생생태·방제방법 본문을 찾지 못했습니다.")
    draft = {
        "format": FORMAT,
        "source": {
            "id": f"NCPMS-{sick_key}-PENDING",
            "title": f"NCPMS 병 상세정보(SVC05) · {crop} {topic} · sickKey {sick_key}",
            "url": NCPMS_URL,
            "publisher": NCPMS_PUBLISHER,
            "license": "이용 조건 미확인 · 운영자 확인 필요",
            "license_status": "unconfirmed",
            "crop": crop,
            "topic": topic,
            "acquisition": acquisition,
            "acquisition_note": note,
            "collected_at": collected_at.isoformat() if collected_at else None,
            "source_date": None,
        },
        "passages": items,
    }
    manifest = Manifest.model_validate(draft)
    manifest.source.id = f"NCPMS-{sick_key}-{content_digest(manifest)[:12]}"
    return checked(manifest, require_scope)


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


NCPMS_LICENSE = "사용자 확인(2026-11-22): 대회 시연 용도 이용 · NCPMS 이용약관 원문은 미대조"
SICK_KEY = re.compile(r"^[A-Z]\d{8}$")


# NCPMS answers HTTPS requests that carry "Accept: application/json" with 404 (checked with
# `ncpms-check` on the operator PC, 2026-12-02); without it the same request works. JSON is
# chosen by serviceType=AA003, not by the header.
NCPMS_HEADERS: dict[str, str] = {}


def _ncpms_get(params: dict[str, str], opener=None, headers: dict[str, str] | None = None) -> dict:
    from urllib.error import URLError
    from urllib.parse import urlencode
    from urllib.request import Request, build_opener

    from app.forecast import NoRedirect

    request = Request(NCPMS_URL + "?" + urlencode(params),
                      headers=NCPMS_HEADERS if headers is None else headers)
    try:
        # HTTPS only, no redirects or certificate bypass. Never print the request URL.
        with (opener or build_opener(NoRedirect())).open(request, timeout=15) as response:
            raw = response.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError
        return json.loads(raw.decode("utf-8-sig"))
    except (URLError, OSError, TimeoutError) as error:
        raise LoadError(
            f"NCPMS HTTPS 요청에 실패했습니다({failure_reason(error)}). HTTP로 바꾸지 않습니다. "
            "DB는 변경하지 않았습니다."
        ) from None
    except (UnicodeError, ValueError):
        raise LoadError(
            "NCPMS 응답을 JSON으로 읽지 못했습니다. DB는 변경하지 않았습니다."
        ) from None


def failure_reason(error: BaseException) -> str:
    """Why an HTTPS request failed, in words; never the URL (it carries the key)."""
    import ssl
    from urllib.error import HTTPError, URLError

    if isinstance(error, HTTPError):
        if 300 <= error.code < 400:
            return f"HTTP {error.code}: 다른 주소로 넘기는 응답이라 따라가지 않음"
        return f"HTTP {error.code}"
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "인증서 확인 실패(SSL): 서버 인증서 체인을 확인하지 못함"
    if isinstance(reason, ssl.SSLError):
        return "SSL 연결 실패"
    if isinstance(reason, (TimeoutError,)) or "timed out" in str(reason):
        return "시간 초과"
    if isinstance(reason, ConnectionRefusedError):
        return "연결 거부: HTTPS(443) 포트가 열려 있지 않을 수 있음"
    if isinstance(reason, ConnectionResetError):
        return "연결이 끊김"
    return f"네트워크 오류 {type(reason).__name__}"


def _sick_rows(data) -> list[dict]:
    found = []

    def walk(value):
        if isinstance(value, dict):
            if "sickKey" in value:
                found.append({name: str(value.get(name, "")) for name in
                              ("cropName", "sickNameKor", "sickNameEng", "sickKey")})
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    return found


def search_ncpms(key: str, crop: str, topic: str, opener=None) -> list[dict]:
    """SVC01 disease search; returns crop, disease name and sickKey rows for a person to pick."""
    data = _ncpms_get({"apiKey": key, "serviceCode": "SVC01", "serviceType": "AA003",
                       "cropName": crop, "sickNameKor": topic, "displayCount": "50",
                       "startPoint": "1"}, opener)
    return _sick_rows(data)


# Request shapes tried by `ncpms-check` to find why a request fails (2026-12-02: HTTPS 404 from
# Python while the same address answers curl). Only status words are printed, never the URL.
CHECK_HEADERS = {
    "지금 방식(Accept JSON, 파이썬 기본)": {"Accept": "application/json"},
    "헤더 없음": {},
    "curl과 같은 헤더": {"User-Agent": "curl/8.9.1", "Accept": "*/*"},
    "브라우저와 같은 헤더": {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                           "Accept": "*/*"},
}


def ncpms_check(key: str, crop: str = "고추", opener=None) -> list[dict]:
    """SVC01 with each header shape and query shape; status words and row counts only."""
    base = {"apiKey": key, "serviceCode": "SVC01", "serviceType": "AA003", "cropName": crop,
            "displayCount": "5", "startPoint": "1"}
    queries = {
        "병 이름 '탄저병'": base | {"sickNameKor": "탄저병"},
        "병 이름 빈 값": base | {"sickNameKor": ""},
        "병 이름 매개변수 없음": base,
    }
    results = []
    for header_name, headers in CHECK_HEADERS.items():
        for query_name, params in queries.items():
            try:
                rows = _sick_rows(_ncpms_get(params, opener, headers))
                results.append({"headers": header_name, "query": query_name, "ok": True,
                                "rows": len(rows)})
            except LoadError as error:
                results.append({"headers": header_name, "query": query_name, "ok": False,
                                "error": str(error).split("(")[1].split(")")[0]
                                if "(" in str(error) else str(error)})
    return results


def ncpms_catalog(key: str, crop: str, opener=None, page_size: int = 50,
                  max_pages: int = 20) -> list[dict]:
    """Every disease NCPMS lists for exactly this crop (SVC01 with an empty disease name)."""
    rows: dict[str, dict] = {}
    for page in range(max_pages):
        data = _ncpms_get({"apiKey": key, "serviceCode": "SVC01", "serviceType": "AA003",
                           "cropName": crop, "sickNameKor": "", "displayCount": str(page_size),
                           "startPoint": str(1 + page * page_size)}, opener)
        found = _sick_rows(data)
        new = [row for row in found if row["sickKey"] not in rows]
        rows.update((row["sickKey"], row) for row in new)
        if len(found) < page_size or not new:
            break
    return sorted((row for row in rows.values() if row["cropName"].strip() == crop),
                  key=lambda row: row["sickKey"])


def fetch_ncpms(key: str, crop: str, topic: str, sick_key: str, now: datetime,
                opener=None) -> Manifest:
    """SVC05 detail for a confirmed sickKey; the response must name the same crop and disease."""
    if not SICK_KEY.match(sick_key):
        raise LoadError("sickKey 형식을 확인하세요(예: D00000195).")
    scope = find_scope(crop, topic)
    if scope is None:
        raise LoadError("scopes.py에 등록된 작물·병만 가져옵니다.")
    manifest, _ = _ncpms_detail(key, scope.crop, scope.topic, sick_key, now, opener)
    return manifest


def _ncpms_detail(key: str, crop: str, topic: str, sick_key: str, now: datetime,
                  opener=None, require_scope: bool = True) -> tuple[Manifest, list[str]]:
    """Manifest of the descriptive fields, and the names of every non-empty detail field."""
    if not SICK_KEY.match(sick_key):
        raise LoadError("sickKey 형식을 확인하세요(예: D00000195).")
    data = _ncpms_get({"apiKey": key, "serviceCode": "SVC05", "sickKey": sick_key}, opener)
    try:
        service = data["service"]
        if crop not in str(service["cropName"]) or str(service["sickNameKor"]) != topic:
            raise ValueError
        texts = {
            field: plain(service[field])
            for field, _ in NCPMS_FIELDS
            if isinstance(service.get(field), str) and service[field].strip()
        }
        if key and any(key in text for text in texts.values()):
            raise ValueError
        fields = sorted(name for name, value in service.items()
                        if isinstance(name, str) and value not in (None, "", [], {}))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LoadError(
            f"NCPMS 응답이 {crop} {topic} 상세가 아닙니다. sickKey를 확인하세요. "
            "DB는 변경하지 않았습니다."
        ) from None
    note = ("운영자가 NCPMS SVC05를 HTTPS로 조회해 증상·발생생태·방제방법 필드만 옮김. "
            "HTML 태그 제거.")
    try:
        manifest = ncpms_manifest(texts, "api_response", note, now, crop, topic, sick_key,
                                  require_scope)
    except LoadError as error:
        # Name the fields the response does have, so a person can see where the text is.
        raise LoadError(f"{error} 응답에 있는 항목: {', '.join(fields) or '없음'}") from None
    manifest.source.license = NCPMS_LICENSE
    manifest.source.license_status = "confirmed"
    return manifest, fields


CATALOG_FORMAT = "fields-clue-ncpms-catalog/1"
CROP_FILE_CODES = {"고추": "pepper"}


def fetch_ncpms_crop(key: str, crop: str, out_dir: Path, now: datetime, opener=None,
                     pause: float = 0.5, sleep=None) -> dict:
    """Every NCPMS disease of one crop: a catalog file and one passage file per disease.

    Writes files only (no DB). Existing passage files are kept, never overwritten. A disease
    whose detail fails is listed with the reason so the run can be repeated for the rest.
    """
    import time

    sleep = sleep or time.sleep
    catalog = ncpms_catalog(key, crop, opener)
    if not catalog:
        raise LoadError(
            f"NCPMS 병 검색(SVC01)에서 '{crop}' 병을 찾지 못했습니다. 작물명을 확인하세요. "
            "DB는 변경하지 않았습니다."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    code = CROP_FILE_CODES.get(crop, "crop")
    items = []
    for index, row in enumerate(catalog):
        name = row["sickNameKor"].strip()
        target = out_dir / f"ncpms-{code}-{row['sickKey']}.json"
        item = {"sickKey": row["sickKey"], "sickNameKor": name,
                "sickNameEng": row["sickNameEng"].strip(), "file": target.name}
        if target.exists():
            items.append(item | {"status": "exists"})
            continue
        if index:
            sleep(pause)
        try:
            # Files for review: the crop's catalog is the scope here; `load` still checks scopes.py.
            manifest, fields = _ncpms_detail(key, crop, name, row["sickKey"], now, opener,
                                             require_scope=False)
            write_manifest(manifest, target)
            items.append(item | {"status": "saved", "passages": len(manifest.passages),
                                 "detail_fields": fields})
        except LoadError as error:
            items.append(item | {"status": "error", "error": str(error)})
    result = {"format": CATALOG_FORMAT, "crop": crop, "source": NCPMS_URL,
              "fetched_at": now.isoformat(), "license": NCPMS_LICENSE, "diseases": items}
    (out_dir / f"ncpms-catalog-{code}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


D4_HEADER = ["정렬번호", "병충해명", "특징", "발생시기 내용", "등록일자"]
D4_URL = "https://www.data.go.kr/data/15122567/fileData.do"
D4_LICENSE = "공공누리 제1유형(출처표시) · CC BY (공공데이터포털 이용허락범위)"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text).replace("\xa0", " ")).strip()


def from_d4_file(path: Path, crop: str, topic: str) -> tuple[Manifest, int]:
    """Rows of the D4 pest file that name the crop in their text and the topic in their title.

    The file has no crop column; rows for other crops share disease names (e.g. spinach
    anthracnose), so a row is used only when its text names the crop. Returns the manifest
    and how many topic rows were left out for not naming the crop.
    """
    scope = find_scope(crop, topic)
    if scope is None:
        raise LoadError(
            "분석 범위(작물·병)에 등록되지 않은 원문입니다. scopes.py를 먼저 확인하세요."
        )
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise LoadError("D4 파일을 읽지 못했습니다. 경로를 확인하세요.") from None
    if len(raw) > MAX_FILE_BYTES:
        raise LoadError("D4 파일이 2MB를 넘습니다.")
    for encoding in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeError:
            continue
    else:
        raise LoadError("D4 파일 인코딩을 확인하지 못했습니다(UTF-8 또는 CP949).")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != D4_HEADER:
        raise LoadError("D4 파일의 열 구성이 예상과 다릅니다: " + ",".join(D4_HEADER))
    items, dates, skipped = [], [], 0
    for row in reader:
        name, body = _clean(row["병충해명"] or ""), _clean(row["특징"] or "")
        if topic not in name or not body:
            continue
        if crop not in body:
            skipped += 1
            continue
        where = f"D4 정렬번호 {row['정렬번호']} · {name} · 등록일자 {row['등록일자']}"
        items.append({"locator": f"{where} · 특징", "text": body})
        period = _clean(row["발생시기 내용"] or "")
        if period and period != ".":
            items.append({"locator": f"{where} · 발생시기 내용", "text": f"발생시기: {period}"})
        dates.append(row["등록일자"])
    if not items:
        raise LoadError(f"본문에 '{crop}'이 적힌 '{topic}' 행이 없습니다.")
    draft = Manifest.model_validate({
        "format": FORMAT,
        "source": {
            "id": f"D4-15122567-{scope.topic_code}-PENDING"[:72],
            "title": f"농림수산식품교육문화정보원 병해충 정보 · {crop} {topic}",
            "url": D4_URL,
            "publisher": "농림수산식품교육문화정보원 (공공데이터포털 15122567)",
            "license": D4_LICENSE,
            "license_status": "confirmed",
            "crop": crop,
            "topic": topic,
            "acquisition": "file_download",
            "acquisition_note": (
                "공공데이터포털 파일 '병해충 정보_20230911'(CSV)에서 "
                "본문에 작물명이 적힌 행만 옮김. 행별 등록일자는 문단 위치에 표시. "
                "내려받은 시각 미상. HTML 특수문자만 정리함."
            ),
            "collected_at": None,
            "source_date": f"파일 기준일 2023-09-11 · 행 등록일 {min(dates)}~{max(dates)}",
        },
        "passages": items,
    })
    draft.source.id = f"D4-15122567-{scope.topic_code}-{content_digest(draft)[:10]}"[:72]
    return checked(draft), skipped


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
    topic: str | None = "탄저병",
) -> dict:
    """Rank loaded official passages by matching query tokens; synthetic rows never appear.

    `topic=None` searches every disease of the crop.
    """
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
            reference_sources.c.topic,
        )
        .select_from(passages)
        .join(sources, sources.c.id == passages.c.source_id)
        .join(reference_sources, reference_sources.c.source_id == sources.c.id)
        .where(
            reference_sources.c.crop == crop,
            reference_sources.c.retired_at.is_(None),
            ~seeded("kb_sources", sources.c.id),
            ~seeded("kb_passages", passages.c.id),
        )
        .order_by(sources.c.id, passages.c.ordinal)
    )
    if topic is not None:
        statement = statement.where(reference_sources.c.topic == topic)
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
                "topic": row["topic"],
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
            reference_sources.c.retired_at,
            reference_sources.c.retired_reason,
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
            "retired_at": aware(row["retired_at"]).isoformat() if row["retired_at"] else None,
        }
        for row in rows
    ]


def retire(engine, source_id: str, reason: str, now: datetime | None = None) -> dict:
    """Hide a superseded source from search; nothing is deleted and it can be listed."""
    reason = reason.strip()
    if not reason or len(reason) > 300:
        raise LoadError("대체 사유를 300자 이내로 적어 주세요.")
    with engine.begin() as connection:
        row = connection.execute(
            select(reference_sources.c.retired_at)
            .where(reference_sources.c.source_id == source_id)
        ).one_or_none()
        if row is None:
            raise LoadError("공식 원문 출처 ID를 찾지 못했습니다.")
        if row.retired_at is not None:
            return {"status": "already_retired", "source_id": source_id}
        connection.execute(
            reference_sources.update()
            .where(reference_sources.c.source_id == source_id)
            .values(retired_at=now or datetime.now(UTC), retired_reason=reason)
        )
    return {"status": "retired", "source_id": source_id}


def load_dir(engine, folder: Path, now: datetime | None = None) -> list[tuple[Path, dict]]:
    """Load every passage file in a folder; one bad file does not stop the others."""
    files = sorted(path for path in folder.glob("*.json")
                   if not path.name.startswith("ncpms-catalog-"))
    if not files:
        raise LoadError("폴더에 원문 파일(*.json)이 없습니다.")
    results = []
    for path in files:
        try:
            results.append((path, load(engine, read_manifest(path), now)))
        except LoadError as error:
            results.append((path, {"error": str(error)}))
        except IntegrityError:
            results.append((path, {"error": "DB 제약으로 이 파일 적재를 취소했습니다."}))
    return results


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
    extract_ncpms.add_argument("--license", help="이용 조건 문구(확인한 경우)")
    fetcher = commands.add_parser(
        "fetch-ncpms", help="NCPMS 작물·병 상세를 HTTPS로 받아 원문 파일 만들기(DB 변경 없음)"
    )
    fetcher.add_argument("--crop", default="고추")
    fetcher.add_argument("--topic", required=True)
    fetcher.add_argument("--sick-key", help="없으면 SVC01로 검색해 sickKey 후보만 출력")
    fetcher.add_argument("--out", type=Path)
    checker = commands.add_parser(
        "ncpms-check", help="NCPMS 요청 방식별 응답 확인(키·주소는 출력하지 않음, DB 변경 없음)"
    )
    checker.add_argument("--crop", default="고추")
    crop_fetcher = commands.add_parser(
        "fetch-ncpms-crop",
        help="NCPMS에 있는 작물의 병 전체를 HTTPS로 받아 목록·원문 파일 만들기(DB 변경 없음)",
    )
    crop_fetcher.add_argument("--crop", default="고추")
    crop_fetcher.add_argument("--out-dir", type=Path, default=Path("ncpms-files"))
    extract_d4 = commands.add_parser("extract-d4", help="D4 병해충 정보 CSV에서 작물·병 행만 변환")
    extract_d4.add_argument("path", type=Path)
    extract_d4.add_argument("--crop", default="고추")
    extract_d4.add_argument("--topic", required=True)
    extract_d4.add_argument("--out", type=Path)
    loader = commands.add_parser("load", help="검토한 원문 파일 적재")
    loader.add_argument("path", type=Path)
    dir_loader = commands.add_parser(
        "load-dir", help="폴더의 원문 파일 전부 적재(병 목록 파일 제외, 파일마다 따로 처리)"
    )
    dir_loader.add_argument("path", type=Path)
    commands.add_parser("list", help="적재된 공식 원문 출처 보기")
    retirer = commands.add_parser("retire", help="대체된 출처를 검색에서 숨기기(삭제 아님)")
    retirer.add_argument("source_id")
    retirer.add_argument("--reason", required=True)
    args = parser.parse_args(argv)

    engine = None
    try:
        if args.command == "extract-ncpms":
            manifest = from_ncpms_file(args.path)
            if args.license:
                manifest.source.license = args.license.strip()[:160]
                manifest.source.license_status = "confirmed"
            write_manifest(manifest, args.out)
            return 0
        if args.command == "fetch-ncpms":
            key = Settings().ncpms_api_key.get_secret_value()
            if not key:
                raise LoadError("Render Environment에 NCPMS_OPENAPI_KEY를 등록하세요.")
            if not args.sick_key:
                print(json.dumps(search_ncpms(key, args.crop, args.topic), ensure_ascii=False))
                return 0
            manifest = fetch_ncpms(key, args.crop, args.topic, args.sick_key, datetime.now(UTC))
            write_manifest(manifest, args.out)
            return 0
        if args.command == "ncpms-check":
            key = Settings().ncpms_api_key.get_secret_value()
            if not key:
                raise LoadError(
                    "NCPMS_OPENAPI_KEY를 서버 환경 또는 저장소 최상위 폴더의 .env에 설정하세요."
                )
            for item in ncpms_check(key, args.crop):
                status = f"성공 · 병 {item['rows']}건" if item["ok"] else f"실패 · {item['error']}"
                print(f"{item['headers']:<28} | {item['query']:<14} | {status}")
            return 0
        if args.command == "fetch-ncpms-crop":
            key = Settings().ncpms_api_key.get_secret_value()
            if not key:
                raise LoadError(
                    "NCPMS_OPENAPI_KEY를 서버 환경 또는 저장소 최상위 폴더의 .env에 설정하세요."
                )
            result = fetch_ncpms_crop(key, args.crop, args.out_dir, datetime.now(UTC))
            counts = {}
            for item in result["diseases"]:
                counts[item["status"]] = counts.get(item["status"], 0) + 1
                print(f"{item['status']:7} {item['sickKey']} {item['sickNameKor']}"
                      + (f" · {item['error']}" if item.get("error") else ""))
            print(json.dumps({"crop": args.crop, "diseases": len(result["diseases"]),
                              **counts, "out_dir": str(args.out_dir)}, ensure_ascii=False))
            return 0
        if args.command == "extract-d4":
            manifest, skipped = from_d4_file(args.path, args.crop, args.topic)
            write_manifest(manifest, args.out)
            print(f"제외: 작물명이 없는 '{args.topic}' 행 {skipped}개", file=sys.stderr)
            return 0
        engine = database_engine(Settings().database_url)
        if args.command == "extract-checklist":
            write_manifest(from_checklist(engine, args.farm_id), args.out)
        elif args.command == "retire":
            print(json.dumps(retire(engine, args.source_id, args.reason), ensure_ascii=False))
        elif args.command == "load":
            print(json.dumps(load(engine, read_manifest(args.path)), ensure_ascii=False))
        elif args.command == "load-dir":
            failed = 0
            for path, result in load_dir(engine, args.path):
                failed += "error" in result
                print(f"{path.name}: " + json.dumps(result, ensure_ascii=False))
            return 1 if failed else 0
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
