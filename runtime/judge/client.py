from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import httpx

from .. import model_options
from ..completions import refusal_reason
from .schema import JudgeError

Complete = Callable[[list[dict[str, object]], int, float], str]

COMPLETIONS_PATH = "/chat/completions"
OK_STATUS = 200
OPENROUTER = "openrouter"
JSON_RESPONSE_FORMAT = {"type": "json_object"}
TEMPERATURE = 0.0
CUT_FINISH_REASONS = ("length", "max_tokens")
CUT_REPLY_REASON = "the judge reply was cut at its token limit"


@dataclass(frozen=True)
class ChatEndpoint:
    provider: str
    base_url: str
    model: str
    api_key: str | None = None


def chat_completer(endpoint: ChatEndpoint, http: httpx.Client) -> Complete:
    """Build a one-shot JSON completer over an OpenAI-compatible chat endpoint.

    Args:
        endpoint: The vendor, root URL, model and key every request is sent with.
        http: Client used for the request, so tests pass a fake transport.

    Returns:
        A callable taking the messages, a reply token budget and a per-request timeout.
    """
    url = endpoint.base_url.rstrip("/") + COMPLETIONS_PATH
    headers = _headers(endpoint.api_key)

    def complete(messages: list[dict[str, object]], max_tokens: int,
                 timeout_in_seconds: float) -> str:
        body = _request_body(endpoint, messages, max_tokens)
        try:
            response = http.post(url, json=body, headers=headers, timeout=timeout_in_seconds)
        except httpx.HTTPError as error:
            raise JudgeError(f"the judge model could not be reached: {type(error).__name__}") from None

        return _reply_text(response)

    return complete


def _headers(api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    return headers


def _request_body(endpoint: ChatEndpoint, messages: list[dict[str, object]],
                  max_tokens: int) -> dict[str, object]:
    body: dict[str, object] = {
        "model": endpoint.model,
        "messages": messages,
        "max_tokens": model_options.max_tokens(endpoint.model, max_tokens),
        "stream": False,
        "response_format": JSON_RESPONSE_FORMAT,
    }
    if model_options.is_temperature_supported(endpoint.provider, endpoint.model):
        body["temperature"] = TEMPERATURE
    if endpoint.provider != OPENROUTER:
        return body

    body["reasoning"] = _reasoning_options(endpoint, messages, max_tokens)
    if body["reasoning"] != model_options.DISABLED_REASONING:
        body["max_tokens"] = max(int(body["max_tokens"]), model_options.MAX_TOKENS_WITH_REASONING)

    return body


def _reasoning_options(endpoint: ChatEndpoint, messages: list[dict[str, object]],
                       max_tokens: int) -> dict[str, object]:
    request = model_options.ChatRequest(
        provider=endpoint.provider, model=endpoint.model, messages=messages, temperature=TEMPERATURE,
        max_tokens=max_tokens, limited_reasoning=False, is_latency_routed=False,
        is_built_in_endpoint=True)

    return model_options.reasoning(request)


def _reply_text(response: httpx.Response) -> str:
    if response.status_code != OK_STATUS:
        raise JudgeError(_refusal_reason(response))

    return _content(response)


def _refusal_reason(response: httpx.Response) -> str:
    reason = refusal_reason(response)
    if reason is None:
        return f"the judge model returned HTTP {response.status_code}"

    return f"the judge model returned HTTP {response.status_code}: {reason}"


def _content(response: httpx.Response) -> str:
    choice = _first_choice(_payload(response))
    _require_whole_reply(choice)

    content = _message_content(choice)
    if not isinstance(content, str) or not content.strip():
        raise JudgeError("the judge model returned no answer")

    return content


def _payload(response: httpx.Response) -> dict[str, object]:
    try:
        payload = response.json()
    except ValueError:
        raise JudgeError("the judge model returned no JSON") from None
    if not isinstance(payload, dict):
        raise JudgeError("the judge model returned no answer")

    return payload


def _first_choice(payload: dict[str, object]) -> dict[str, object]:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise JudgeError("the judge model returned no answer")

    return choices[0]


def _require_whole_reply(choice: dict[str, object]) -> None:
    if choice.get("finish_reason") in CUT_FINISH_REASONS:
        raise JudgeError(CUT_REPLY_REASON)


def _message_content(choice: dict[str, object]) -> object:
    message = choice.get("message")

    return message.get("content") if isinstance(message, dict) else None
