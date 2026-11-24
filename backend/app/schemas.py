from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.knowledge.scopes import enabled_crops

Status = Literal["done", "later", "unknown"]
Kind = Literal["watering", "fertilizing", "spraying", "symptom", "other"]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class FarmInput(Input):
    name: str = Field(min_length=1, max_length=80)
    crop: str = Field(default="고추", max_length=20)
    planted_on: date | None = None
    repeat_cropping: bool = False


    @field_validator("crop")
    @classmethod
    def analysed_crop(cls, value: str) -> str:
        if value not in enabled_crops():
            raise ValueError("현재 분석하는 작물만 등록할 수 있어요.")
        return value


class FarmOutput(FarmInput):
    model_config = ConfigDict(from_attributes=True)
    id: str
    shared: bool = True  # shared demo farm (no visitor owner)
    editable: bool = True  # the current account may change this farm


class RecordInput(Input):
    recorded_on: date
    kind: Kind
    notes: str = Field(min_length=1, max_length=2000)
    status: Status = "unknown"


class RecordOutput(RecordInput):
    model_config = ConfigDict(from_attributes=True)
    id: str
    farm_id: str
    version: int


class StatusInput(Input):
    status: Status
    version: int = Field(ge=1)


class ChangeOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: Status
    version: int
    changed_at: datetime
