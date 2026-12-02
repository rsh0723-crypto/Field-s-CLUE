"""Read-only official text browsing; separate from reviewed decision evidence."""

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from app.knowledge.official_passages import search_references

router = APIRouter(prefix="/knowledge", tags=["official references"])


@router.get("/references")
def references(
    request: Request,
    q: str = Query("", max_length=200),
    crop: str = Query("고추", max_length=20),
    topic: str | None = Query(None, max_length=40),
):
    """Every disease of the crop unless `topic` names one (0006)."""
    try:
        with request.app.state.engine.connect() as connection:
            return search_references(connection, q, crop=crop, topic=topic or None)
    except SQLAlchemyError:
        raise HTTPException(
            503, "공식 원문을 불러오지 못했어요. 관리자가 DB 초기화를 확인해야 해요."
        ) from None
