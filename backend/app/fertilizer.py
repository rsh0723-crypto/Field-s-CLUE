"""Fertilizer guidance from official RDA soil services, shown as the services give it.

Decisions: docs/soil-fertilizer.md (user, 2026-12-02). Nothing here chooses a fertilizer or works
out an amount of its own; the app shows the standard N-P-K amounts per 10a for the crop and the
farm's own soil test values, with their source and fetch time.

- Standard use per crop (작물별 비료 표준사용량): no location needed, cached per crop code.
- Soil test chemistry (토양검정 화학성 V2): by the farm's parcel number (PNU). The PNU comes only
  from the farm's own address search (never typed in), is kept on the server, shown as the lot
  address, sent only to the RDA service, and only after the person confirms the lot and agrees.
- Parcel prescription (비료사용처방, 토양검정 기반): same parcel number and the crop's prescription
  code (its own code table, not the standard-use one; data/knowledge/fertilizer-crops.json).
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode
from urllib.request import Request as UrlRequest
from urllib.request import build_opener
from uuid import UUID, uuid4
from xml.etree import ElementTree

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    delete,
    insert,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.checklists import aware
from app.forecast import NoRedirect
from app.geocoding import AddressError
from app.models import Base, Farm, cultivation_of
from app.routes import farm_exists

BASE = "https://apis.data.go.kr/1390802/SoilEnviron/"
STANDARD_URL = BASE + "FrtlzrStdUse/getSoilFrtlzrQyList"
SOIL_TEST_URL = BASE + "SoilExam/V2/getSoilExam"
# 2026-12-03: paths from the data.go.kr preview (user): rice and non-rice crops.
PRESCRIPTION_URL = BASE + "FrtlzrUse/getSoilFrtlzrExamInfo"
SOURCE = "농촌진흥청 국립농업과학원 (공공데이터포털, 공공누리 제4유형)"
CROPS_FILE = Path(__file__).resolve().parents[1] / "data" / "knowledge" / "fertilizer-crops.json"
STANDARD_TTL = timedelta(days=30)
MAX_BYTES = 512 * 1024
PNU = re.compile(r"^\d{19}$")
# Fields kept from a soil test, with the unit soil tests report them in (the API page gives
# names only; units are the usual soil test units and are shown as such).
SOIL_FIELDS = {
    "ACID": ("산도(pH)", ""), "OM": ("유기물", "g/kg"), "VLDPHA": ("유효인산", "mg/kg"),
    "POSIFERT_K": ("치환성 칼륨", "cmol+/kg"), "POSIFERT_CA": ("치환성 칼슘", "cmol+/kg"),
    "POSIFERT_MG": ("치환성 마그네슘", "cmol+/kg"), "VLDSIA": ("유효규산", "mg/kg"),
    "ELCD": ("전기전도도(EC)", "dS/m"),
}
EXAM_FIELDS = ("Any_Year", "Exam_Day", "Exam_Type")
RESULT_TAGS = {"Result_Code", "result_Code", "resultCode"}
STANDARD_FIELDS = ("pre_Fert_N", "pre_Fert_P", "pre_Fert_K",
                   "post_Fert_N", "post_Fert_P", "post_Fert_K")
COMPOST_FIELDS = ("pre_Compost_Cattl", "pre_Compost_Pig", "pre_Compost_Chick", "pre_Compost_Mix")
WAITING = ("이 재배 방식은 비료사용처방 작물 목록에 없어 필지 처방은 보여 드리지 못해요. "
           "표준량을 참고하세요.")
NOTICE = (
    "공식 표준량과 토양검정 값을 그대로 보여 줘요. 비료 종류·제품을 고르지 않아요. "
    "내 밭에 맞는 처방서는 시군 농업기술센터에 흙을 맡기면 무료로 받을 수 있어요."
)

farm_parcels = Table(
    "farm_parcels",
    Base.metadata,
    Column("farm_id", ForeignKey("farms.id"), primary_key=True),
    Column("pnu", String(19), nullable=False),
    Column("jibun", String(200), nullable=False),
    Column("consented_at", DateTime(timezone=True), nullable=False),
    Column("version", Integer, nullable=False),
    CheckConstraint("version > 0", name="ck_farm_parcels_version"),
)
farm_soil_tests = Table(
    "farm_soil_tests",
    Base.metadata,
    Column("id", String(36), primary_key=True),
    Column("farm_id", ForeignKey("farms.id"), index=True, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("status", String(12), nullable=False),  # found | none
    Column("exams", JSON, nullable=False),
    # 0022: the parcel's prescription for the chosen crop code, when one was found.
    Column("prescription", JSON),
)
fertilizer_standards = Table(
    "fertilizer_standards",
    Base.metadata,
    Column("crop_code", String(5), primary_key=True),
    Column("crop_name", String(80), nullable=False),
    Column("amounts", JSON, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)


class SoilApiError(Exception):
    """Operator-safe message; never the key or the request URL."""


def _key(raw: str) -> str:
    key = raw.strip()
    return unquote(key) if "%" in key else key


def fetch_items(url: str, params: dict[str, str], key: str, opener=None) -> tuple[str, list[dict]]:
    """(result code, items) from a SoilEnviron XML response. HTTPS only, no redirects."""
    if not key:
        raise SoilApiError("토양 정보 서비스 키가 서버에 설정되지 않았어요.")
    request = UrlRequest(url + "?" + urlencode({"serviceKey": _key(key), **params}))
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=15) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        raise SoilApiError(f"토양 정보 서비스가 응답하지 않았어요(HTTP {error.code}).") from None
    except (URLError, OSError, TimeoutError):
        raise SoilApiError("토양 정보 서비스에 연결하지 못했어요. 잠시 후 다시 해 주세요.") \
            from None
    if len(raw) > MAX_BYTES:
        raise SoilApiError("토양 정보 응답이 너무 커요.")
    text = raw.decode("utf-8-sig", errors="replace")
    if key in text or _key(key) in text:
        raise SoilApiError("토양 정보 응답을 확인하지 못했어요.")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise SoilApiError("토양 정보 응답을 읽지 못했어요.") from None
    code = next(((el.text or "").strip() for el in root.iter() if el.tag in RESULT_TAGS), "")
    items = [{child.tag: (child.text or "").strip() for child in item}
             for item in root.iter("item")]
    return code, items


def soil_test(key: str, pnu: str, opener=None) -> list[dict]:
    """Soil tests of one parcel, newest first, with only the listed fields."""
    if not PNU.match(pnu):
        raise SoilApiError("필지 번호 형식이 맞지 않아요.")
    code, items = fetch_items(SOIL_TEST_URL, {"PNU_CD": pnu}, key, opener)
    if not items and code not in {"", "200", "00", "03", "301"}:
        raise SoilApiError(f"토양검정 조회가 거절됐어요(결과 코드 {code}).")
    exams = [{name: item.get(name, "") for name in (*EXAM_FIELDS, *SOIL_FIELDS)}
             for item in items]
    return sorted(exams, key=lambda exam: exam.get("Exam_Day", ""), reverse=True)


def standard_use(key: str, crop_code: str, opener=None) -> dict | None:
    code, items = fetch_items(STANDARD_URL, {"fstd_Crop_Code": crop_code}, key, opener)
    if not items:
        if code not in {"", "301", "03"}:
            raise SoilApiError(f"표준사용량 조회가 거절됐어요(결과 코드 {code}).")
        return None
    item = items[0]
    return {"crop_name": item.get("fstd_Crop_Nm", ""),
            "amounts": {name: item.get(name, "") for name in STANDARD_FIELDS}}


def prescription(key: str, pnu: str, crop_code: str, opener=None) -> dict | None:
    """The parcel's soil-test-based prescription for one crop, or None when it has none."""
    if not PNU.match(pnu):
        raise SoilApiError("필지 번호 형식이 맞지 않아요.")
    code, items = fetch_items(PRESCRIPTION_URL, {"PNU_Code": pnu, "crop_Code": crop_code},
                              key, opener)
    if not items:
        if code not in {"", "301", "03"}:
            raise SoilApiError(f"비료사용처방 조회가 거절됐어요(결과 코드 {code}).")
        return None
    item = items[0]
    return {"crop_code": crop_code, "crop_name": item.get("crop_Nm", ""),
            "amounts": {name: item.get(name, "") for name in STANDARD_FIELDS},
            "compost": {name: item.get(name, "") for name in COMPOST_FIELDS},
            "unit": "kg/10a", "source": SOURCE}


def _crops_file() -> dict:
    return json.loads(CROPS_FILE.read_text(encoding="utf-8"))


def crop_variants(crop: str) -> dict[str, str]:
    """Cultivation type → standard crop code for one crop (data/knowledge/fertilizer-crops.json)."""
    return _crops_file().get("crops", {}).get(crop, {})


def prescription_code(crop: str, variant: str | None) -> str | None:
    """The prescription service's crop code for this crop and cultivation type, if confirmed."""
    codes = _crops_file().get("prescription_codes", {}).get(crop, {})
    return codes.get(variant or "") or None


router = APIRouter(prefix="/farms/{farm_id}/fertilizer", tags=["fertilizer"])


def _crop(session: Session, farm_id: UUID) -> str:
    return _farm(session, farm_id)[0]


def _farm(session: Session, farm_id: UUID) -> tuple[str, str]:
    """(crop, cultivation) of the farm; cultivation is the farm's saved type (0023)."""
    farm_exists(session, farm_id)
    crop = session.scalar(select(Farm.crop).where(Farm.id == str(farm_id))) or ""
    return crop, cultivation_of(session, str(farm_id))


def cached_standard(session: Session, key: str, crop_code: str, now: datetime,
                    opener=None) -> dict | None:
    row = session.execute(select(fertilizer_standards)
                          .where(fertilizer_standards.c.crop_code == crop_code)).mappings().first()
    if row is None or now - aware(row["fetched_at"]) > STANDARD_TTL:
        try:
            found = standard_use(key, crop_code, opener)
        except SoilApiError:
            found = None  # keep showing the older copy if there is one
        if found:
            session.execute(delete(fertilizer_standards)
                            .where(fertilizer_standards.c.crop_code == crop_code))
            session.execute(insert(fertilizer_standards).values(
                crop_code=crop_code, crop_name=found["crop_name"], amounts=found["amounts"],
                fetched_at=now))
            session.commit()
            row = {"crop_code": crop_code, "fetched_at": now, **found}
    if row is None:
        return None
    return {"crop_code": row["crop_code"], "crop_name": row["crop_name"],
            "amounts": row["amounts"], "fetched_at": aware(row["fetched_at"]).isoformat(),
            "unit": "kg/10a", "source": SOURCE}


def parcel_view(session: Session, farm_id: str) -> dict | None:
    row = session.execute(select(farm_parcels.c.jibun, farm_parcels.c.consented_at,
                                 farm_parcels.c.version)
                          .where(farm_parcels.c.farm_id == farm_id)).mappings().first()
    if row is None:
        return None
    return {"jibun": row["jibun"], "consented_at": aware(row["consented_at"]).isoformat(),
            "version": row["version"]}


def latest_test(session: Session, farm_id: str) -> dict | None:
    row = session.execute(select(farm_soil_tests).where(farm_soil_tests.c.farm_id == farm_id)
                          .order_by(farm_soil_tests.c.fetched_at.desc()).limit(1)).mappings().first()
    if row is None:
        return None
    return {"status": row["status"], "fetched_at": aware(row["fetched_at"]).isoformat(),
            "exams": row["exams"], "source": SOURCE, "prescription": row["prescription"],
            "fields": {name: {"label": label, "unit": unit}
                       for name, (label, unit) in SOIL_FIELDS.items()}}


@router.get("")
def fertilizer(farm_id: UUID, request: Request):
    now = datetime.now(UTC)
    key = request.app.state.settings.soil_environ_api_key.get_secret_value()
    try:
        with Session(request.app.state.engine) as session:
            crop, cultivation = _farm(session, farm_id)
            variants = crop_variants(crop)
            chosen = cultivation if cultivation in variants else next(iter(variants), None)
            opener = getattr(request.app.state, "soil_opener", None)
            standard = (cached_standard(session, key, variants[chosen], now, opener)
                        if chosen else None)
            return {"crop": crop, "variants": list(variants), "variant": chosen,
                    "standard": standard, "parcel": parcel_view(session, str(farm_id)),
                    "soil_test": latest_test(session, str(farm_id)),
                    "prescription": {"available": bool(prescription_code(crop, chosen)),
                                     "reason": "" if prescription_code(crop, chosen) else WAITING},
                    "notice": NOTICE}
    except SQLAlchemyError:
        raise HTTPException(503, "비료 정보를 불러오지 못했어요.") from None


class ParcelSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    query: str = Field(min_length=5, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")


@router.post("/parcel-search")
def parcel_search(farm_id: UUID, body: ParcelSearch, request: Request):
    """Lot candidates for the farm, from the same address search as the farm location."""
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
    try:
        found = request.app.state.address_search.search(
            str(farm_id), body.query,
            request.app.state.settings.kakao_rest_api_key.get_secret_value().strip())
    except AddressError as error:
        raise HTTPException(error.status, str(error)) from None
    return [{"selection_token": item["selection_token"], "jibun": item["jibun"]}
            for item in found if item.get("jibun")]


class ParcelChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    selection_token: str = Field(min_length=40, max_length=80)
    is_my_field: Literal[True]
    agree_to_send: Literal[True]


@router.patch("/parcel")
def save_parcel(farm_id: UUID, body: ParcelChoice, request: Request):
    """Keep the confirmed lot (PNU server-side). Both confirmations are required by schema."""
    try:
        match = request.app.state.address_search.selected(str(farm_id), body.selection_token)
    except AddressError as error:
        raise HTTPException(error.status, str(error)) from None
    if not match.pnu or not match.jibun:
        raise HTTPException(422, "지번이 있는 주소를 골라 주세요.")
    now = datetime.now(UTC)
    try:
        with Session(request.app.state.engine) as session, session.begin():
            farm_exists(session, farm_id)
            current = parcel_view(session, str(farm_id))
            # A new lot makes earlier soil tests belong to another parcel: drop them.
            session.execute(delete(farm_soil_tests)
                            .where(farm_soil_tests.c.farm_id == str(farm_id)))
            session.execute(delete(farm_parcels).where(farm_parcels.c.farm_id == str(farm_id)))
            session.execute(insert(farm_parcels).values(
                farm_id=str(farm_id), pnu=match.pnu, jibun=match.jibun, consented_at=now,
                version=(current["version"] + 1) if current else 1))
            return parcel_view(session, str(farm_id))
    except SQLAlchemyError:
        raise HTTPException(503, "필지를 저장하지 못했어요.") from None


@router.delete("/parcel", status_code=204)
def delete_parcel(farm_id: UUID, request: Request):
    """Forget the lot and every soil test fetched for it."""
    try:
        with Session(request.app.state.engine) as session, session.begin():
            farm_exists(session, farm_id)
            session.execute(delete(farm_soil_tests)
                            .where(farm_soil_tests.c.farm_id == str(farm_id)))
            session.execute(delete(farm_parcels).where(farm_parcels.c.farm_id == str(farm_id)))
    except SQLAlchemyError:
        raise HTTPException(503, "필지를 지우지 못했어요.") from None


@router.post("/soil-test")
def fetch_soil_test(farm_id: UUID, request: Request):
    """Ask the RDA services for this farm's lot (soil test, and prescription when the crop code is
    known) and keep the answer with its time."""
    key = request.app.state.settings.soil_environ_api_key.get_secret_value()
    opener = getattr(request.app.state, "soil_opener", None)
    with Session(request.app.state.engine) as session:
        crop, cultivation = _farm(session, farm_id)
        pnu = session.scalar(select(farm_parcels.c.pnu)
                             .where(farm_parcels.c.farm_id == str(farm_id)))
    variants = crop_variants(crop)
    chosen = cultivation if cultivation in variants else next(iter(variants), None)
    crop_code = prescription_code(crop, chosen)
    if pnu is None:
        raise HTTPException(409, "먼저 밭의 지번을 확인하고 동의해 주세요.")
    try:
        exams = soil_test(key, pnu, opener)
    except SoilApiError as error:
        raise HTTPException(502, str(error)) from None
    prescribed = None
    if exams and crop_code:
        try:
            prescribed = prescription(key, pnu, crop_code, opener)
        except SoilApiError:
            prescribed = None  # the soil test is still worth keeping
    now = datetime.now(UTC)
    try:
        with Session(request.app.state.engine) as session, session.begin():
            session.execute(insert(farm_soil_tests).values(
                id=str(uuid4()), farm_id=str(farm_id), fetched_at=now,
                status="found" if exams else "none", exams=exams, prescription=prescribed))
            return latest_test(session, str(farm_id))
    except SQLAlchemyError:
        raise HTTPException(503, "토양검정 결과를 저장하지 못했어요.") from None
