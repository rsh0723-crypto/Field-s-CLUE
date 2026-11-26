import json
import re
from collections.abc import Callable
from typing import Protocol, TypedDict
from urllib.error import HTTPError, URLError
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
    """Provider failure with no underlying request or response contents.

    `detail` is a short reason safe to show an operator (status code and the API's error
    message with any key-like text removed); it never holds the request or the key.
    """

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


REASONING_EFFORT = "low"
REASONING_OUTPUT_TOKENS = 3000


def is_reasoning(model: str) -> bool:
    """OpenAI models that think before answering (gpt-5 family, o-series)."""
    name = model.strip().lower()
    return name.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4"))


KEYISH = re.compile(r"sk-[A-Za-z0-9*_\-]+")


def _http_detail(error: HTTPError) -> str:
    try:
        body = json.loads(error.read(4096) or b"{}")
        message = str(body.get("error", {}).get("message", ""))[:300]
    except (ValueError, OSError, AttributeError):
        message = ""
    return f"HTTP {error.code}: {KEYISH.sub('[키 가림]', message)}".strip()


class Provider(Protocol):
    def select(self, context: ProviderInput) -> object: ...


class FakeProvider:
    def __init__(self, responder: Callable[[ProviderInput], object]):
        self.responder = responder

    def select(self, context: ProviderInput) -> object:
        return self.responder(context)


def responses_json(key: str, model: str, instructions: str, payload: object, name: str,
                   schema: dict, max_output_tokens: int = 512,
                   image_jpeg_b64: str | None = None, timeout: float = 12,
                   usage: dict | None = None) -> object:
    """One bounded Responses API call that must return a single strict JSON object.

    With `image_jpeg_b64`, the request carries one re-encoded JPEG (no EXIF) next to the text.
    """
    text = json.dumps(payload, ensure_ascii=False)
    user_input: object = text if image_jpeg_b64 is None else [{
        "role": "user",
        "content": [
            {"type": "input_text", "text": text},
            {"type": "input_image", "image_url": f"data:image/jpeg;base64,{image_jpeg_b64}"},
        ],
    }]
    body = {
        "model": model,
        "store": False,
        "instructions": instructions,
        "input": user_input,
        "max_output_tokens": max_output_tokens,
        "text": {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}},
    }
    if is_reasoning(model):
        # Reasoning models spend output tokens on thinking first: keep it short and leave room.
        body["reasoning"] = {"effort": REASONING_EFFORT}
        body["max_output_tokens"] = max(max_output_tokens, REASONING_OUTPUT_TOKENS)
    try:
        request = Request(
            RESPONSES_URL,
            json.dumps(body).encode("utf-8"),
            {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        )
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise ValueError
        result = json.loads(data)
        if usage is not None:
            spent = result.get("usage") or {}
            usage.update({
                "model": model,
                "input_tokens": spent.get("input_tokens", 0),
                "output_tokens": spent.get("output_tokens", 0),
                "reasoning_tokens": (spent.get("output_tokens_details") or {}).get(
                    "reasoning_tokens", 0),
            })
        if result["status"] != "completed":
            reason = (result.get("incomplete_details") or {}).get("reason", result["status"])
            raise ProviderError("설명 공급자 응답을 사용할 수 없습니다.", f"응답 미완료: {reason}")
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
    except HTTPError as error:
        raise ProviderError("설명 공급자 응답을 사용할 수 없습니다.", _http_detail(error)) from None
    except (URLError, OSError) as error:
        reason = "시간 초과" if "timed out" in str(error) else type(error).__name__
        raise ProviderError("설명 공급자 응답을 사용할 수 없습니다.",
                            f"연결 실패: {reason}") from None
    except (ValueError, KeyError, TypeError) as error:
        raise ProviderError("설명 공급자 응답을 사용할 수 없습니다.",
                            f"응답 형식 오류: {type(error).__name__}") from None


class OpenAIProvider:
    def __init__(self, key: str, model: str):
        self._key = key
        self._model = model

    def select(self, context: ProviderInput) -> object:
        return responses_json(
            self._key,
            self._model,
            "Choose a focus and zero-based references from the supplied counts. "
            "Use null for no observation. Never invent a diagnosis, action, or coordinate.",
            context,
            "case_selection",
            ModelSelection.model_json_schema(),
        )
