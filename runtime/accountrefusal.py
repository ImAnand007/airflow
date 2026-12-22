from __future__ import annotations

from .errors import ACCOUNT_REFUSED_STATUS, NO_CREDIT_STATUS
from .usage import fields

INVALID_REQUEST_STATUS = 400
INVALID_KEY_REASON = "API_KEY_INVALID"
INVALID_KEY_REFUSAL = "api key not valid"                # Gemini says it with a 400, as if the request were wrong
NO_CREDIT_REFUSAL = "your credit balance is too low"     # Anthropic says it with a 400 too


def account_status(error: dict[str, object]) -> int | None:
    """What a refusal as an invalid request says of the account itself, None when it is about the request.

    Only the vendor's own first words count: the rest of a message may quote the request.
    """
    message = error.get("message")
    opening = message.lower() if isinstance(message, str) else ""
    if opening.startswith(INVALID_KEY_REFUSAL) or _names_an_invalid_key(error.get("details")):
        return ACCOUNT_REFUSED_STATUS

    return NO_CREDIT_STATUS if opening.startswith(NO_CREDIT_REFUSAL) else None


def _names_an_invalid_key(details: object) -> bool:
    return isinstance(details, list) and any(fields(detail).get("reason") == INVALID_KEY_REASON for detail in details)
