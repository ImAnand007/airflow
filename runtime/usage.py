from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .errors import NO_CREDIT_STATUS, RATE_LIMIT_STATUS

if TYPE_CHECKING:
    from .planner import Call

_MAXIMUM_COUNT = (1 << 31) - 1
_AUTH_ERRORS = frozenset({"authentication_failed", "authentication_error", "invalid_api_key", "unauthorized"})
_LIMIT_ERRORS = frozenset({"rate_limit", "rate_limit_exceeded", "rate_limit_error", "usage_limit_reached",
                           "resource_exhausted"})
_CREDIT_ERROR = "insufficient_quota"
_SERVICE_ERRORS = {"api_error": 500, "timeout_error": 504, "overloaded_error": 529}


def fields(record: object) -> dict[str, object]:
    """Treat absent or malformed JSON objects as empty."""
    return record if isinstance(record, dict) else {}


def failure_status(error: object) -> int | None:
    """Classify structured failures without consulting untrusted generated text."""
    details = fields(error)
    for name in ("status_code", "status", "code", "type"):
        code = details.get(name) if details else error
        if type(code) is int and 400 <= code <= 599:
            return code
        if not isinstance(code, str):
            continue
        if len(code) == 3 and code.isascii() and code.isdecimal() and 400 <= int(code) <= 599:
            return int(code)
        if code.lower() in _AUTH_ERRORS:
            return 401
        if code.lower() == _CREDIT_ERROR:
            return NO_CREDIT_STATUS
        if code.lower() in _LIMIT_ERRORS:
            return RATE_LIMIT_STATUS
        if code.lower() in _SERVICE_ERRORS:
            return _SERVICE_ERRORS[code.lower()]

    return None


def _count(number: object) -> int | None:
    return number if type(number) is int and 0 <= number <= _MAXIMUM_COUNT else None


def _cost(amount: object) -> float | None:
    if type(amount) not in (int, float, str):
        return None
    try:
        cost = float(amount)
    except (ValueError, OverflowError):
        return None

    return cost if math.isfinite(cost) and cost >= 0 else None


def read_chat_usage(call: Call, event: dict[str, object]) -> None:
    """Read the most recent totals, keeping a separate cost-only event."""
    usage = fields(event.get("usage"))
    gateway = fields(fields(event.get("providerMetadata")).get("gateway"))
    cost = _cost(usage.get("cost", gateway.get("cost")))
    if cost is not None:
        call.cost_usd = cost

    inputs = fields(usage.get("prompt_tokens_details"))
    outputs = fields(usage.get("completion_tokens_details"))
    _set_counts(call, (usage.get("prompt_tokens"), usage.get("completion_tokens")),
                (inputs.get("cached_tokens"), outputs.get("reasoning_tokens")))


def read_codex_usage(call: Call, usage: object) -> None:
    """Codex includes cached and reasoning tokens in the reported totals."""
    counts = fields(usage)
    _set_counts(call, (counts.get("input_tokens"), counts.get("output_tokens")),
                (counts.get("cached_input_tokens"), counts.get("reasoning_output_tokens")))


def _set_counts(call: Call, totals: tuple[object, object], included: tuple[object, object]) -> None:
    prompt, completion = map(_count, totals)
    if prompt is None or completion is None:
        return

    cached, reasoning = map(_count, included)
    call.prompt_tokens = prompt
    call.completion_tokens = completion
    call.cached_tokens = cached if cached is not None and cached <= prompt else 0
    call.reasoning_tokens = reasoning if reasoning is not None and reasoning <= completion else None
    call.usage_reported = True


@dataclass(frozen=True)
class Spend:
    """What one billed request reported."""

    cost_usd: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int | None = None
    reported: bool = False


def spend_of(call: Call) -> Spend:
    """What this call has reported so far."""
    return Spend(call.cost_usd, call.prompt_tokens, call.completion_tokens, call.cached_tokens,
                 call.reasoning_tokens, call.usage_reported)


def add_spend(call: Call, spend: Spend) -> None:
    """Add an earlier request's usage to this call, so a retried turn charges both."""
    if spend.cost_usd is not None:
        call.cost_usd = (call.cost_usd or 0.0) + spend.cost_usd
    call.prompt_tokens += spend.prompt_tokens
    call.completion_tokens += spend.completion_tokens
    call.cached_tokens += spend.cached_tokens
    if spend.reasoning_tokens is not None:
        call.reasoning_tokens = (call.reasoning_tokens or 0) + spend.reasoning_tokens
    call.usage_reported = call.usage_reported or spend.reported


class ClaudeUsage:
    def __init__(self, call: Call) -> None:
        self._call = call
        self._counts: dict[str, int] = {}

    def update(self, usage: object) -> None:
        """Combine cumulative message deltas with the most recent input breakdown."""
        counts = fields(usage)
        for name in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            count = _count(counts.get(name))
            if count is not None:
                self._counts[name] = count

        if "input_tokens" not in self._counts:
            return

        reads = self._counts.get("cache_read_input_tokens", 0)
        writes = self._counts.get("cache_creation_input_tokens", 0)
        prompt = self._counts["input_tokens"] + reads + writes
        _set_counts(self._call, (prompt, self._counts.get("output_tokens")), (reads, None))
