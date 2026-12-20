from __future__ import annotations

import os
from functools import cache

import httpx
import yaml

from ..lang import ROOT
from .client import Complete
from .schema import JudgeError

SETTINGS_FILE = "anthropic.yaml"
MESSAGES_PATH = "/v1/messages"
OK_STATUS = 200
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_API_VERSION = "2026-10-21"
DEFAULT_MAX_TOKENS = 8000
DEFAULT_EFFORT = "low"
DEFAULT_FALLBACK_BETA = "server-side-fallback-2026-07-01"
DEFAULT_FALLBACK_VALUE = "default"
CUT_STOP_REASONS = ("max_tokens",)
CUT_REPLY_REASON = "the judge reply was cut at its token limit"


@cache
def _settings() -> dict[str, object]:
    path = os.path.join(ROOT, "data", SETTINGS_FILE)
    with open(path, encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def _setting(name: str, fallback: object) -> object:
    value = _settings().get(name)
    return fallback if value is None else value


def _effort() -> str:
    effort = str(_setting("effort", DEFAULT_EFFORT))
    if effort not in EFFORTS:
        raise JudgeError(f"unknown anthropic effort {effort!r}; known: {', '.join(EFFORTS)}")

    return effort


def _fallback_enabled() -> bool:
    return bool(_setting("fallback", True))


def _headers(api_key: str | None) -> dict[str, str]:
    headers = {"anthropic-version": str(_setting("api_version", DEFAULT_API_VERSION)),
               "content-type": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    if _fallback_enabled():
        headers["anthropic-beta"] = str(_setting("fallback_beta", DEFAULT_FALLBACK_BETA))

    return headers


def messages_completer(base_url: str | None, api_key: str | None, model: str,
                       http: httpx.Client) -> Complete:
    """Build a one-shot completer over the native Claude Messages wire.

    Args:
        base_url: Root of the Messages API, or None for the one in data/anthropic.yaml.
        api_key: The key sent as `x-api-key`, or None for an endpoint that needs none.
        model: Model name sent on every request.
        http: Client used for the request, so tests pass a fake transport.
    """
    root = (base_url or str(_setting("base_url", DEFAULT_BASE_URL))).rstrip("/")
    endpoint = root + MESSAGES_PATH
    headers = _headers(api_key)

    def complete(messages: list[dict[str, object]], max_tokens: int,
                 timeout_in_seconds: float) -> str:
        body = _body(model, messages, max_tokens)
        try:
            response = http.post(endpoint, json=body, headers=headers, timeout=timeout_in_seconds)
        except httpx.HTTPError as error:
            raise JudgeError(f"the judge model could not be reached: {type(error).__name__}") from None

        return _reply_text(response)

    return complete


def _body(model: str, messages: list[dict[str, object]], max_tokens: int) -> dict[str, object]:
    system, rounds = _split_system(messages)
    body: dict[str, object] = {
        "model": model,
        "max_tokens": max(max_tokens, int(_setting("max_tokens", DEFAULT_MAX_TOKENS))),
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [_message(round) for round in rounds],
        "output_config": {"effort": _effort()},
    }
    if _fallback_enabled():
        body["fallbacks"] = str(_setting("fallback_value", DEFAULT_FALLBACK_VALUE))

    return body


def _split_system(messages: list[dict[str, object]]) -> tuple[str, list[dict[str, object]]]:
    if messages and messages[0].get("role") == "system":
        return str(messages[0].get("content") or ""), messages[1:]

    return "", messages


def _message(source: dict[str, object]) -> dict[str, object]:
    return {"role": source.get("role", "user"), "content": _content(source.get("content"))}


def _content(content: object) -> object:
    if not isinstance(content, list):
        return content

    return [_block(block) for block in content if isinstance(block, dict)]


def _block(block: dict[str, object]) -> dict[str, object]:
    if block.get("type") != "image_url":
        return block
    image = block.get("image_url")
    url = image.get("url") if isinstance(image, dict) else None

    return _image_block(str(url or ""))


def _image_block(data_url: str) -> dict[str, object]:
    header, separator, encoded = data_url.partition(",")
    if not separator or not encoded or not header.startswith("data:"):
        raise JudgeError("the picture is not a base64 data URL")
    media_type = header[len("data:"):].removesuffix(";base64")

    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": encoded}}


def _reply_text(response: httpx.Response) -> str:
    if response.status_code != OK_STATUS:
        raise JudgeError(f"the judge model returned HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise JudgeError("the judge model returned no JSON") from None
    if not isinstance(payload, dict):
        raise JudgeError("the judge model returned no answer")
    if payload.get("stop_reason") == "refusal":
        raise JudgeError("the judge model refused the request")
    if payload.get("stop_reason") in CUT_STOP_REASONS:
        raise JudgeError(CUT_REPLY_REASON)
    text = _text_blocks(payload.get("content"))
    if not text.strip():
        raise JudgeError("the judge model returned no answer")

    return text


def _text_blocks(content: object) -> str:
    if not isinstance(content, list):
        return ""
    parts = [block.get("text") for block in content
             if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)]

    return "".join(parts)
