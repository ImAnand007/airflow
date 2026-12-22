from __future__ import annotations

import json

import httpx

from .accountrefusal import INVALID_REQUEST_STATUS, account_status
from .errors import NO_CREDIT_STATUS, RATE_LIMIT_STATUS
from .usage import failure_status, fields

MAXIMUM_REFUSAL_CHARACTERS = 200
REASONING_MENTIONS = ("reasoning", "thinking")
# How a server on this Mac says that its model reads no pictures, whatever the status: llama.cpp with a 500, as if it
# had failed, and mlx-lm with a 404.
PICTURE_REFUSALS = ("image input is not supported", "only 'text' content type is supported")
# And that the request does not fit in the context its model was loaded with, which a picture alone may cause.
SIZE_REFUSALS = ("context size", "context length", "context window")


def _raw_error_of(response: httpx.Response) -> object:
    try:
        body = json.loads(response.read())
    except (ValueError, RecursionError, httpx.HTTPError, httpx.StreamError):
        return None
    if isinstance(body, list) and len(body) == 1:     # Gemini wraps the error of its chat endpoint in a list
        body = body[0]

    return fields(body).get("error")


def _error_of(response: httpx.Response) -> dict[str, object]:
    return fields(_raw_error_of(response))


def refusal_status(response: httpx.Response) -> int:
    """The status of a refusal, read as what it says when its vendor reports the account with another one."""
    if response.status_code == RATE_LIMIT_STATUS and failure_status(_error_of(response)) == NO_CREDIT_STATUS:
        return NO_CREDIT_STATUS
    if response.status_code == INVALID_REQUEST_STATUS:
        return account_status(_error_of(response)) or INVALID_REQUEST_STATUS

    return response.status_code


def _message_of(response: httpx.Response) -> str | None:
    message = _error_of(response).get("message")
    if not isinstance(message, str) or not message.strip():
        return None

    return message


def refusal_reason(response: httpx.Response) -> str | None:
    """The provider's own short reason for refusing a request, cut and escaped for display."""
    message = _message_of(response)
    if message is None:
        return None

    from .axtree import untrusted_text

    return untrusted_text(message, MAXIMUM_REFUSAL_CHARACTERS)


def refusal_mentions_reasoning(response: httpx.Response) -> bool:
    """Whether the vendor's own refusal message names reasoning, the only reason to remember one."""
    return _mentions(response, REASONING_MENTIONS)


def refuses_pictures(response: httpx.Response) -> bool:
    """Whether the server itself says that the model it serves reads no pictures, whatever the status."""
    return _mentions(response, PICTURE_REFUSALS)


def refuses_size(response: httpx.Response) -> bool:
    """Whether the request was too long for the context the server gave its model."""
    return _mentions(response, SIZE_REFUSALS)


def _mentions(response: httpx.Response, phrases: tuple[str, ...]) -> bool:
    error = _raw_error_of(response)     # mlx-lm writes it as a bare text
    message = error if isinstance(error, str) else _message_of(response) or ""

    return any(phrase in message.lower() for phrase in phrases)
