from dataclasses import asdict
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import tools
from app.agent.drafts import Draft, read_draft, sign_draft, update_case
from app.agent.provider import Provider, ProviderError, ProviderInput
from app.agent.schemas import ConfirmationInput, ModelSelection, PreviewInput
from app.cases.models import cases
from app.knowledge.actions import PESTICIDE_LOOKUP_URL, get_reviewed_actions


class PrivateInputRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def no_input_echo(request):
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(status_code=422, content={"detail": "관측 입력을 확인하세요."})

        return no_input_echo


router = APIRouter(
    prefix="/farms/{farm_id}/cases/{case_id}/assistant",
    tags=["case assistant"],
    route_class=PrivateInputRoute,
)

_FOCUS_TEXT = {
    "summary": "검토된 근거와 관측으로 계산한 점검 결과입니다.",
    "weather": "보관된 예보를 확인하세요. 공식 병해 예측이 아닙니다.",
    "observation": "입력한 관측을 확인한 뒤 저장할 수 있습니다.",
}


def _scope(session: Session, farm_id: str, case_id: str):
    if (
        session.scalar(
            select(cases.c.id).where(
                cases.c.farm_id == farm_id,
                cases.c.id == case_id,
            )
        )
        is None
    ):
        raise HTTPException(404, "해당 밭의 사례를 찾을 수 없습니다.")
    farm = tools.get_farm_context(session, farm_id)
    return farm, tools.crop_scope(session, farm["crop"])


def _selection(provider: Provider | None, packet: ProviderInput) -> tuple[ModelSelection, str]:
    fallback = ModelSelection(
        focus="summary",
        action_indices=list(range(packet["action_count"])),
        observation_index=0 if packet["observation_states"] else None,
    )
    if provider is None:
        return fallback, "template"
    try:
        parsed = ModelSelection.model_validate(provider.select(packet))
        indices = parsed.action_indices
        index = parsed.observation_index
        if (
            len(set(indices)) != len(indices)
            or not all(0 <= value < packet["action_count"] for value in indices)
            or (index is not None and not 0 <= index < len(packet["observation_states"]))
        ):
            raise ValueError
    except (ProviderError, ValidationError, ValueError):
        return fallback, "template"
    return parsed, "model"


@router.post("/preview")
def preview(farm_id: UUID, case_id: UUID, body: PreviewInput, request: Request):
    engine = request.app.state.engine
    farm_key, case_key = str(farm_id), str(case_id)
    actions = []
    references = []
    with Session(engine) as session:
        farm, crop_id = _scope(session, farm_key, case_key)
        valid_clues = tools.reviewed_clue_ids(session, crop_id)
        if any(item.clue_id not in valid_clues for item in body.observations):
            raise HTTPException(422, "검토된 범위의 관측 단서만 사용할 수 있습니다.")
        ranking = tools.rank_candidates(session, case_key, crop_id)
        weather = tools.get_weather_summary(session, farm["grid"])
        if ranking.outcome == "shown" and ranking.candidates:
            candidate = ranking.candidates[0].id
            actions = [
                asdict(item)
                for item in get_reviewed_actions(session.connection(), candidate).actions
                if item.scope_crop_id == crop_id
            ][:20]
            references = [
                {key: source[key] for key in ("id", "locator", "url")}
                for source in tools.search_sources(session, "", crop_id, candidate)
            ]
    packet: ProviderInput = {
        "held": ranking.outcome == "held",
        "candidate_count": len(ranking.candidates),
        "action_count": len(actions),
        "rain_event_count": len(weather["events"]),
        "observation_states": [item.state for item in body.observations],
    }
    selected, mode = _selection(request.app.state.agent_provider, packet)
    draft = None
    if selected.observation_index is not None:
        proposal = body.observations[selected.observation_index]
        data = Draft(id=uuid4(), case_id=case_id, **proposal.model_dump())
        draft = {
            "token": sign_draft(data, request.app.state.agent_draft_key),
            **proposal.model_dump(),
        }
    rule_result = asdict(ranking)
    if ranking.outcome == "held":
        rule_result["candidates"] = []
    message = _FOCUS_TEXT[selected.focus]
    if selected.focus == "summary" and ranking.outcome == "held":
        message = "추가 확인이 필요해 판단을 보류했습니다."
    return {
        "mode": mode,
        "message": message,
        "farm": farm,
        "weather": weather,
        "rule": rule_result,
        "next_question": tools.next_question(ranking),
        "actions": actions,
        "focused_action_ids": [actions[index]["action_id"] for index in selected.action_indices],
        "source_references": references,
        "source_status": "available" if references else "unconfirmed",
        "pesticide_lookup_url": PESTICIDE_LOOKUP_URL,
        "draft": draft,
    }


@router.post("/confirm")
def confirm(farm_id: UUID, case_id: UUID, body: ConfirmationInput, request: Request):
    if not body.confirmed:
        raise HTTPException(422, "관측 내용을 확인한 뒤 저장하세요.")
    try:
        draft = read_draft(body.draft_token, request.app.state.agent_draft_key)
    except (ValueError, ValidationError):
        raise HTTPException(422, "초안을 다시 생성하고 내용을 확인하세요.") from None
    if draft.case_id != case_id:
        raise HTTPException(404, "해당 사례의 관측 초안을 찾을 수 없습니다.")
    with Session(request.app.state.engine) as session, session.begin():
        if session.get_bind().dialect.name == "sqlite":
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        _, crop_id = _scope(session, str(farm_id), str(case_id))
        if draft.clue_id not in tools.reviewed_clue_ids(session, crop_id):
            raise HTTPException(409, "관측 범위가 변경됐습니다. 새 초안을 확인하세요.")
        version = update_case(session, draft)
    return {"observation_id": draft.id, "version": version}
