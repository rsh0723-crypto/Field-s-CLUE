import json
from collections.abc import Callable
from typing import Protocol, TypedDict
from urllib.error import URLError
from urllib.request import Request, build_opener

from app.agent.schemas import ModelSelection, State
from app.forecast import NoRedirect

RESPONSES_URL = "https://api.openai.com/v1/responses"
MAX_RESPONSE_BYTES = 128 * 1024


class ProviderInput(TypedDict):
    held: bool
    candidate_count: int
    action_count: int
    rain_event_count: int
    observation_states: list[State]


class ProviderError(Exception):
    """Provider failure with no underlying request or response contents."""


class Provider(Protocol):
    def select(self, context: ProviderInput) -> object: ...


class FakeProvider:
    def __init__(self, responder: Callable[[ProviderInput], object]):
        self.responder = responder

    def select(self, context: ProviderInput) -> object:
        return self.responder(context)


class OpenAIProvider:
    def __init__(self, key: str, model: str):
        self._key = key
        self._model = model

    def select(self, context: ProviderInput) -> object:
        body = {
            "model": self._model,
            "store": False,
            "instructions": (
                "Choose a focus and zero-based references from the supplied counts. "
                "Use null for no observation. Never invent a diagnosis, action, or coordinate."
            ),
            "input": json.dumps(context),
            "max_output_tokens": 512,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "case_selection",
                    "strict": True,
                    "schema": ModelSelection.model_json_schema(),
                }
            },
        }
        try:
            request = Request(
                RESPONSES_URL,
                json.dumps(body).encode("utf-8"),
                {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
            )
            with build_opener(NoRedirect()).open(request, timeout=12) as response:
                data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError
            result = json.loads(data)
            if result["status"] != "completed":
                raise ValueError
            texts = [
                part["text"]
                for item in result["output"]
                if item["type"] == "message"
                for part in item["content"]
                if part["type"] == "output_text"
            ]
            if len(texts) != 1:
                raise ValueError
            return json.loads(texts[0])
        except (URLError, OSError, ValueError, KeyError, TypeError):
            raise ProviderError("설명 공급자 응답을 사용할 수 없습니다.") from None
