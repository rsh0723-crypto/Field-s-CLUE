from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool

Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]
State = Literal["support", "counter", "unknown", "unreadable"]
Focus = Literal["summary", "weather", "observation"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FarmToolInput(Input):
    farm_id: UUID


class CaseToolInput(Input):
    case_id: UUID


class ActionsToolInput(Input):
    candidate_id: Code


class SourceToolInput(ActionsToolInput):
    crop: Code
    query: str = Field(max_length=120)


class ObservationInput(Input):
    clue_id: Code
    state: State


class PreviewInput(Input):
    observations: list[ObservationInput] = Field(default_factory=list, max_length=24)


class ConfirmationInput(Input):
    draft_token: str = Field(max_length=512, pattern=r"^[A-Za-z0-9_-]+\.[a-f0-9]{64}$")
    confirmed: StrictBool


class UpdateCaseInput(CaseToolInput, ConfirmationInput):
    pass


TOOL_SCHEMAS = {
    "get_farm_context": FarmToolInput.model_json_schema(),
    "get_weather_summary": FarmToolInput.model_json_schema(),
    "rank_candidates": CaseToolInput.model_json_schema(),
    "next_question": CaseToolInput.model_json_schema(),
    "get_reviewed_actions": ActionsToolInput.model_json_schema(),
    "search_sources": SourceToolInput.model_json_schema(),
    "update_case": UpdateCaseInput.model_json_schema(),
}


class ModelSelection(Input):
    model_config = ConfigDict(extra="forbid", strict=True)
    focus: Focus
    action_indices: list[int]
    observation_index: int | None
