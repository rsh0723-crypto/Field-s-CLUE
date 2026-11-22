"""Free-question endpoints. GET is rule routing for everyone; POST adds the model for admins."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.ask import MAX_QUESTION, answer_question
from app.routes import farm_exists

router = APIRouter(prefix="/farms/{farm_id}/ask", tags=["free questions"])


class AskInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=2, max_length=MAX_QUESTION)


def _answer(request: Request, farm_id: UUID, question: str, provider):
    try:
        with Session(request.app.state.engine) as session:
            farm_exists(session, farm_id)
            return answer_question(session, str(farm_id), question, provider)
    except SQLAlchemyError:
        raise HTTPException(
            503, "질문에 답할 자료를 불러오지 못했어요. 잠시 후 다시 시도해 주세요."
        ) from None


@router.get("")
def ask_with_rules(request: Request, farm_id: UUID,
                   q: str = Query(min_length=2, max_length=MAX_QUESTION)):
    # Read-only reviewers use this path: no model call and no paid quota.
    return _answer(request, farm_id, q.strip(), None)


@router.post("")
def ask_with_model(request: Request, farm_id: UUID, body: AskInput):
    # Admin only (write method); shares the AI request limits with the case assistant.
    return _answer(request, farm_id, body.question, request.app.state.ask_provider)
