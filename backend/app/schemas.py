from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["done", "later", "unknown"]
Kind = Literal["watering", "fertilizing", "spraying", "symptom", "other"]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class FarmInput(Input):
    name: str = Field(min_length=1, max_length=80)
    crop: Literal["고추"] = "고추"
    planted_on: date
    repeat_cropping: bool = False


class FarmOutput(FarmInput):
    model_config = ConfigDict(from_attributes=True)
    id: str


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
