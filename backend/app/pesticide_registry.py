"""D5 registration list: operator fetch → snapshot in the DB → shown as it is (decision 0003).

    uv run --no-sync python -m app.pesticide_registry load --crop 고추 --disease 탄저병
    uv run --no-sync python -m app.pesticide_registry load --crop 고추 --vectors
    uv run --no-sync python -m app.pesticide_registry list

Only the whitelisted registry fields are kept, rows must name the crop and the disease, and the
app never picks, ranks or rewrites a product. Dilution, timing and counts are the registry text.
"""

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4
from xml.etree import ElementTree

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import JSON, Column, DateTime, Integer, String, Table, insert, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import database_engine
from app.knowledge.actions import PESTICIDE_LOOKUP_URL
from app.knowledge.scopes import find_scope, read_vectors, scopes_for_crop, vector_names
from app.models import Base, Farm
from app.pesticide_probe import ENDPOINT, MAX_BYTES, ProbeError, _xml_items, fetch

snapshots = Table(
    "pesticide_registry_snapshots",
    Base.metadata,
    Column("id", String(36), primary_key=True),
    Column("crop", String(40), nullable=False),
    Column("disease", String(80), nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("total_count", Integer, nullable=False),
    Column("excluded_count", Integer, nullable=False),
    Column("rows", JSON, nullable=False),
    Column("source", String(40), nullable=False),
)

# Registry field → kept as it is. Labels follow the 농약안전정보시스템 search screen (see docs).
FIELDS = ("pestiCode", "diseaseUseSeq", "cropName", "diseaseWeedName", "useName", "pestiKorName",
          "pestiBrandName", "compName", "engName", "indictSymbl", "pestiUse", "dilutUnit",
          "useSuittime", "useNum", "applyFirstRegDate")
PAGE = 50
MAX_ROWS = 2000
NOTICE = ("농약안전정보시스템 등록 정보를 조회 시점 그대로 보여 줘요. 추천이 아니에요. "
          "사용 전 반드시 제품 라벨과 최신 등록 정보를 확인하세요.")


class RegistryError(Exception):
    """Safe operator message; never the key or the request URL."""


def _page(key: str, crop: str, disease: str, start: int, opener=None) -> tuple[int, list[dict]]:
    params = {"apiKey": key, "serviceCode": "SVC01", "serviceType": "AA001",
              "displayCount": str(PAGE), "startPoint": str(start), "cropName": crop,
              "diseaseWeedName": disease}
    try:
        _, _, raw = fetch(params, opener)
    except ProbeError as error:
        raise RegistryError(str(error)) from None
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError
        text = raw.decode("utf-8-sig").replace(key, "") if key else raw.decode("utf-8-sig")
        rows, header = _xml_items(ElementTree.fromstring(text.encode()))
        total = int(header["totalCount"])
    except (UnicodeError, ValueError, KeyError, ElementTree.ParseError):
        raise RegistryError(
            "등록 정보 응답 형식을 확인하지 못했습니다. DB는 변경하지 않았습니다."
        ) from None
    return total, rows


def clean(row: dict) -> dict:
    return {name: str(row.get(name, "")).strip()[:300] for name in FIELDS}


def fetch_all(key: str, crop: str, disease: str, opener=None) -> tuple[int, list[dict], int]:
    if not key:
        raise RegistryError(
            "Render Environment에 Pesticide_Registration_OPENAPI_KEY를 등록하세요."
        )
    total, rows = _page(key, crop, disease, 1, opener)
    if total > MAX_ROWS:
        raise RegistryError(
            f"조회 결과가 {total}건으로 {MAX_ROWS}건을 넘습니다. DB는 변경하지 않았습니다."
        )
    start = 1 + PAGE
    while start <= total:
        _, more = _page(key, crop, disease, start, opener)
        if not more:
            break
        rows += more
        start += PAGE
    kept, seen = [], set()
    for row in map(clean, rows):
        ident = (row["pestiCode"], row["diseaseUseSeq"], row["cropName"])
        if crop not in row["cropName"] or disease not in row["diseaseWeedName"] or ident in seen:
            continue
        seen.add(ident)
        kept.append(row)
    if len(rows) < total:
        raise RegistryError(
            f"전체 {total}건 중 {len(rows)}건만 받았습니다. 다시 실행하세요. "
            "DB는 변경하지 않았습니다."
        )
    return total, kept, len(rows) - len(kept)


def search_names(topic: str) -> list[str]:
    """Registry search names for a catalog topic: '점무늬병, 흰별무늬병' is two names and a note in
    brackets is dropped ('토마토반점위조바이러스(TSWV)'), 2026-12-05."""
    names = [re.sub(r"\([^)]*\)", "", part).strip() for part in topic.split(",")]
    return [name for name in names if name]


def names_disease(field: str, name: str, others: list[str]) -> bool:
    """The registry field names this disease itself, not a longer one that contains it:
    점무늬병 is not 세균점무늬병 or 갈색점무늬병, 모자이크병 is not 누른모자이크병."""
    for longer in sorted((o for o in others if name in o and o != name), key=len, reverse=True):
        field = field.replace(longer, " ")
    return name in field


def load(engine, key: str, crop: str, disease: str, now: datetime | None = None,
         opener=None) -> dict:
    """Every search name of the topic, whole disease names only, stored under the topic.
    A complete answer with no row for this disease is stored as an empty snapshot (nothing
    registered). It replaces earlier rows only when the registry did answer with rows of other
    names: a blank answer (total 0) never hides rows stored before. 2026-12-05: 점무늬병's old
    snapshot was 세균점무늬병 + 갈색점무늬병 rows (120 + 97 = 217) kept by a partial-name match."""
    others = [n for scope in scopes_for_crop(crop) for n in search_names(scope.topic)]
    total, kept, excluded, seen = 0, [], 0, set()
    for name in search_names(disease) or [disease]:
        count, rows, dropped = fetch_all(key, crop, name, opener)
        total += count
        excluded += dropped
        for row in rows:
            ident = (row["pestiCode"], row["diseaseUseSeq"], row["cropName"])
            if ident in seen:
                continue
            if not names_disease(row["diseaseWeedName"], name, others):
                excluded += 1
                continue
            seen.add(ident)
            kept.append(row)
    now = now or datetime.now(UTC)
    if not kept:
        with engine.connect() as connection:
            before = latest(connection, crop, disease)
        if not total and before is not None and before["rows"]:
            raise RegistryError(
                "작물·병해충이 일치하는 등록 정보가 없습니다. DB는 변경하지 않았습니다."
            )
    with engine.begin() as connection:
        connection.execute(insert(snapshots).values(
            id=str(uuid4()), crop=crop, disease=disease, fetched_at=now, total_count=total,
            excluded_count=excluded, rows=kept, source="psis_api",
        ))
    return {"status": "loaded" if kept else "none_registered", "crop": crop, "disease": disease,
            "total_count": total, "kept": len(kept), "excluded": excluded,
            "fetched_at": now.isoformat()}


def load_vector(engine, key: str, crop: str, vector: str, now: datetime | None = None,
                opener=None) -> dict:
    """Registered insecticides for a virus-carrying insect (2026-12-03), saved under the
    vector name. Each search name comes from the official text; rows must contain the vector
    name ('목화진딧물' is kept for 진딧물). Nothing is stored unless every name was read."""
    entry = read_vectors().get(crop, {}).get(vector)
    if not entry:
        raise RegistryError("disease-vectors.json에 등록된 매개충만 적재합니다.")
    total, kept, excluded, seen = 0, [], 0, set()
    for name in entry.get("search_names") or [vector]:
        try:
            count, rows, dropped = fetch_all(key, crop, name, opener)
        except RegistryError as error:
            if "일치하는" in str(error):
                continue
            raise
        total += count
        excluded += dropped
        for row in rows:
            ident = (row["pestiCode"], row["diseaseUseSeq"], row["cropName"])
            if vector in row["diseaseWeedName"] and ident not in seen:
                seen.add(ident)
                kept.append(row)
    if not kept:
        raise RegistryError(
            "작물·해충이 일치하는 등록 정보가 없습니다. DB는 변경하지 않았습니다."
        )
    now = now or datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(insert(snapshots).values(
            id=str(uuid4()), crop=crop, disease=vector, fetched_at=now, total_count=total,
            excluded_count=excluded, rows=kept, source="psis_api",
        ))
    return {"status": "loaded", "crop": crop, "vector": vector, "total_count": total,
            "kept": len(kept), "excluded": excluded, "fetched_at": now.isoformat()}


def latest(connection, crop: str, disease: str):
    return connection.execute(
        select(snapshots).where(snapshots.c.crop == crop, snapshots.c.disease == disease)
        .order_by(snapshots.c.fetched_at.desc()).limit(1)
    ).mappings().first()


def summary(engine) -> list[dict]:
    with engine.connect() as connection:
        rows = connection.execute(
            select(snapshots.c.crop, snapshots.c.disease, snapshots.c.fetched_at,
                   snapshots.c.total_count, snapshots.c.excluded_count)
            .order_by(snapshots.c.crop, snapshots.c.disease, snapshots.c.fetched_at)
        ).mappings()
        return [{**row, "fetched_at": row["fetched_at"].isoformat()} for row in rows]


router = APIRouter(tags=["pesticide registry"])


@router.get("/farms/{farm_id}/pesticide-registrations")
def registrations(request: Request, farm_id: UUID,
                  disease: Annotated[str, Query(min_length=1, max_length=40)]):
    """Latest stored registry rows for this farm's crop and a scoped disease; no model involved."""
    try:
        with Session(request.app.state.engine) as session:
            crop = session.scalar(select(Farm.crop).where(Farm.id == str(farm_id)))
            if crop is None:
                raise HTTPException(404, "밭을 찾을 수 없어요.")
            scope = find_scope(crop, disease)
            vector = disease in vector_names(crop)
            if not vector and (scope is None or not scope.enabled):
                raise HTTPException(404, "이 작물에서 다루지 않는 병해충이에요.")
            name = disease if vector else scope.topic
            found = latest(session.connection(), crop, name)
    except SQLAlchemyError:
        raise HTTPException(503, "등록 정보를 불러오지 못했어요.") from None
    base = {"crop": crop, "disease": name, "vector": vector, "notice": NOTICE,
            "lookup_url": PESTICIDE_LOOKUP_URL, "source": "농약안전정보시스템(농촌진흥청)"}
    if found is None:
        return base | {"available": False, "rows": []}
    fetched = found["fetched_at"]
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=UTC)
    return base | {"available": True, "fetched_at": fetched.isoformat(),
                   "total_count": found["total_count"], "rows": found["rows"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.pesticide_registry")
    commands = parser.add_subparsers(dest="command", required=True)
    loader = commands.add_parser("load", help=f"{ENDPOINT} 전체 페이지를 받아 스냅샷 저장")
    loader.add_argument("--crop", default="고추")
    loader.add_argument("--disease", default="탄저병")
    loader.add_argument("--all", action="store_true", help="작물의 등록된 병 전부(0006)")
    loader.add_argument("--vectors", action="store_true",
                        help="바이러스를 옮기는 해충(disease-vectors.json) 등록 약제")
    commands.add_parser("list")
    args = parser.parse_args(argv)
    settings = Settings()
    engine = database_engine(settings.database_url)
    try:
        if args.command == "load" and args.vectors:
            key = settings.pesticide_api_key.get_secret_value()
            results, failed = [], 0
            for vector in vector_names(args.crop):
                try:
                    results.append(load_vector(engine, key, args.crop, vector))
                except RegistryError as error:
                    failed += 1
                    results.append({"status": "failed", "vector": vector,
                                    "message": str(error)})
            for item in results:
                print(json.dumps(item, ensure_ascii=False))
            return 1 if failed or not results else 0
        if args.command == "load" and args.all:
            key = settings.pesticide_api_key.get_secret_value()
            results, failed = [], 0
            for scope in scopes_for_crop(args.crop):
                try:
                    results.append(load(engine, key, scope.crop, scope.topic))
                except RegistryError as error:
                    failed += 1
                    results.append({"status": "failed", "disease": scope.topic,
                                    "message": str(error)})
            for item in results:
                print(json.dumps(item, ensure_ascii=False))
            return 1 if failed else 0
        if args.command == "load":
            if find_scope(args.crop, args.disease) is None:
                raise RegistryError("scopes.py에 등록된 작물·병해충만 적재합니다.")
            result = load(engine, settings.pesticide_api_key.get_secret_value(),
                          args.crop, args.disease)
        else:
            result = summary(engine)
    except RegistryError as error:
        print(json.dumps({"status": "failed", "message": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
