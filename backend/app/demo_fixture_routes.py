"""Read-only view of the explicitly owned synthetic fixture, not clinical evidence."""

import json

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.cases.models import case_actions, case_candidates, case_confirmations, cases
from app.demo_fixture import FARM_ID, SEED_KEY, FixtureError, registry, verify, where_key
from app.knowledge.models import entities, passages, sources
from app.models import Farm

router = APIRouter(prefix="/demo", tags=["synthetic demo"])


def snapshot(connection):
    entries = registry(connection)
    if not entries:
        return None
    state = verify(connection)
    if state["missing_rows"]:
        raise HTTPException(503, "고정 데모의 일부 자료가 없습니다. 관리자 확인이 필요해요.")
    def rows(table, *conditions):
        keys = [json.loads(entry.row_key) for entry in entries if entry.table_name == table.name]
        if not keys:
            return []
        owned = or_(*(and_(*where_key(table, key)) for key in keys))
        return list(connection.execute(select(table).where(*conditions, owned)).mappings())

    farm = connection.execute(select(Farm.id, Farm.name).where(Farm.id == FARM_ID)).one_or_none()
    if farm is None:
        raise HTTPException(503, "고정 데모 밭이 없습니다. 관리자 확인이 필요해요.")
    labels = {row["id"]: row["label"] for row in rows(entities)}
    examples = []
    for case in sorted(rows(cases, cases.c.farm_id == FARM_ID), key=lambda row: row["season"]):
        examples.append(
            {
                "id": case["id"],
                "season": case["season"],
                "status": case["status"],
                "candidates": [
                    {
                        "label": labels.get(row["candidate_id"], "합성 후보"),
                        "decision": row["decision"],
                        "reason": row["gate_reason"],
                    }
                    for row in rows(case_candidates, case_candidates.c.case_id == case["id"])
                ],
                "confirmations": [
                    {"grade": row["grade"], "note": row["note"]}
                    for row in rows(case_confirmations, case_confirmations.c.case_id == case["id"])
                ],
                "actions": [
                    {"label": labels.get(row["action_id"], "합성 항목"), "status": row["status"]}
                    for row in rows(case_actions, case_actions.c.case_id == case["id"])
                ],
            }
        )
    return {
        "seed_key": SEED_KEY,
        "farm_id": farm.id,
        "farm_name": farm.name,
        "synthetic": True,
        "modified_rows": state["modified_rows"],
        "cases": examples,
        "sources": [
            {
                "id": row["id"],
                "title": row["title"],
                "publisher": row["publisher"],
                "license": row["license"],
                "url": row["url"],
                "passages": [
                    {"locator": p["locator"], "text": p["text"]}
                    for p in rows(passages, passages.c.source_id == row["id"])
                ],
            }
            for row in rows(sources)
        ],
        "warning": "합성 시연 자료입니다. 실제 기관 확인·농업 지침·평가 정답이 아닙니다.",
    }


@router.get("/fixture")
def get_fixture(request: Request):
    try:
        with request.app.state.engine.connect() as connection:
            return snapshot(connection)
    except (SQLAlchemyError, FixtureError, ValueError):
        raise HTTPException(503, "고정 데모를 준비 중이에요. 관리자에게 문의해 주세요.") from None
