"""Import reviewed provider XML as regional references, never field diagnosis."""

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID
from xml.etree import ElementTree

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.checklists import aware
from app.models import FarmSoil
from app.routes import farm_exists

router = APIRouter(prefix="/farms/{farm_id}/soil", tags=["regional-soil"])
MAX_BODY = 250 * 1024
DRAINAGE = {
    "exceswell_Drain_Area": "매우 양호",
    "well_Drain_Area": "양호",
    "moderwell_Drain_Area": "약간 양호",
    "moderpoor_Drain_Area": "약간 불량",
    "poor_Drain_Area": "불량",
    "excespoor_Drain_Area": "매우 불량",
    "etc_Area": "기타",
}
SUITABILITY = {
    "high_Suit_Area": "최적지",
    "suit_Area": "적지",
    "poss_Area": "가능지",
    "low_Suit_Area": "저위생산지",
    "etc_Area": "기타",
}


class SoilInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drainage_xml: str = Field(min_length=1, max_length=100000)
    suitability_xml: str = Field(min_length=1, max_length=100000)
    confirmed_mapping: Literal[True]
    version: int = Field(ge=0)


class AreaOutput(BaseModel):
    code: str
    label: str
    area_ha: str


class TableOutput(BaseModel):
    source: str
    source_url: str
    service: str
    unit: Literal["ha"]
    total_ha: str
    areas: list[AreaOutput]


class SoilOutput(BaseModel):
    farm_id: str
    region_code: str
    region_name: str
    crop: Literal["고추"] = "고추"
    resolution: Literal["regional_statistics"] = "regional_statistics"
    imported_at: datetime
    reference_date: None = None
    version: int
    drainage: TableOutput
    suitability: TableOutput


def one(parent, name):
    matches = parent.findall(name)
    if len(matches) != 1:
        raise ValueError("XML의 필수 항목이 없거나 중복됩니다.")
    return matches[0]


def text(parent, name):
    node = one(parent, name)
    if len(node) or node.text is None or not node.text.strip():
        raise ValueError("XML의 필수 값이 비어 있거나 잘못됐습니다.")
    return node.text.strip()


def parse_table(xml, fields, service, source_url):
    if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        raise ValueError("DTD와 엔티티가 포함된 XML은 가져올 수 없습니다.")
    try:
        root = ElementTree.fromstring(xml.lstrip("\ufeff"))
    except ElementTree.ParseError:
        raise ValueError("올바른 XML 파일을 선택해 주세요.") from None
    nodes = list(root.iter())
    if len(nodes) > 2000:
        raise ValueError("XML의 구조가 예상 범위를 벗어났습니다.")
    for node in nodes:
        # Accept namespace-qualified official XML while keeping cardinality checks.
        node.tag = node.tag.rsplit("}", 1)[-1]
    if root.tag != "response" or text(one(root, "header"), "result_Code") != "200":
        raise ValueError("정상 처리된 토양 API 응답이 아닙니다.")
    item = one(one(one(root, "body"), "items"), "item")
    region = text(item, "stdg_Cd")
    name = text(item, "bjd_Nm")
    if not re.fullmatch(r"[0-9]{10}", region) or len(name) > 120:
        raise ValueError("법정동코드 또는 지역명을 확인해 주세요.")
    if fields is SUITABILITY and (
        text(item, "soil_Crop_Cd") != "CR022" or text(item, "soil_Crop_Nm") != "고추"
    ):
        raise ValueError("고추(CR022) 토양적성 자료만 지원합니다.")
    areas = []
    total = Decimal(0)
    for code, label in fields.items():
        raw = text(item, code)
        if len(raw) > 30:
            raise ValueError("면적 값의 범위를 확인하세요.")
        try:
            value = Decimal(raw)
        except InvalidOperation:
            raise ValueError("면적은 0 이상의 숫자여야 합니다.") from None
        if not value.is_finite() or value < 0 or value > 1000000000:
            raise ValueError("면적은 0 이상 10억ha 이하의 유한한 숫자여야 합니다.")
        # Bound formatting of exponent notation and excessive fractional precision.
        if not -6 <= value.as_tuple().exponent <= 9:
            raise ValueError("면적의 소수 자릿수 또는 지수 범위를 확인하세요.")
        if not value:
            value = Decimal(0)
        total += value
        areas.append({"code": code, "label": label, "area_ha": format(value, "f")})
    return (
        region,
        name,
        {
            "source": "국립농업과학원 토양도 기반 통계 V2",
            "source_url": source_url,
            "service": service,
            "unit": "ha",
            "total_ha": format(total, "f"),
            "areas": areas,
        },
    )


def output(row):
    return {
        "farm_id": row.farm_id,
        "region_code": row.region_code,
        "region_name": row.region_name,
        "imported_at": aware(row.imported_at),
        "version": row.version,
        "drainage": row.drainage,
        "suitability": row.suitability,
    }


@router.get("", response_model=SoilOutput | None)
def get_soil(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        row = session.get(FarmSoil, str(farm_id))
        return output(row) if row else None


@router.post("/import", response_model=SoilOutput)
async def import_soil(farm_id: UUID, request: Request):
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_BODY:
            raise HTTPException(413, "파일 합계는 250KB 이하여야 합니다.")
    try:
        body = SoilInput.model_validate_json(bytes(chunks))
        code, name, drainage = parse_table(
            body.drainage_xml,
            DRAINAGE,
            "getSoilDrngGradSpecificInfo",
            "https://www.data.go.kr/data/15144796/openapi.do",
        )
        other_code, other_name, suitability = parse_table(
            body.suitability_xml,
            SUITABILITY,
            "getSoilCropFitInfo",
            "https://www.data.go.kr/data/15144182/openapi.do",
        )
        if (code, name) != (other_code, other_name):
            raise ValueError("두 토양 자료의 법정동코드와 지역명이 일치해야 합니다.")
    except ValidationError:
        raise HTTPException(422, "파일·버전·지역 확인 항목을 확인해 주세요.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        farm_exists(session, farm_id)
        row = session.get(FarmSoil, str(farm_id))
        if (row.version if row else 0) != body.version:
            raise HTTPException(409, "토양 자료가 변경됐습니다. 새로고침 후 다시 가져오세요.")
        if row and (row.region_code, row.region_name, row.drainage, row.suitability) == (
            code,
            name,
            drainage,
            suitability,
        ):
            return output(row)
        values = {
            "region_code": code,
            "region_name": name,
            "drainage": drainage,
            "suitability": suitability,
            "imported_at": datetime.now(UTC),
            "version": body.version + 1,
        }
        try:
            if row:
                result = session.execute(
                    update(FarmSoil)
                    .where(FarmSoil.farm_id == str(farm_id), FarmSoil.version == body.version)
                    .values(**values)
                )
                if result.rowcount != 1:
                    raise HTTPException(409, "토양 자료가 변경됐습니다. 새로고침해 주세요.")
            else:
                row = FarmSoil(farm_id=str(farm_id), **values)
                session.add(row)
            session.commit()
            session.refresh(row)
        except IntegrityError:
            session.rollback()
            raise HTTPException(
                409, "동시에 토양 자료가 변경됐습니다. 새로고침해 주세요."
            ) from None
        return output(row)
