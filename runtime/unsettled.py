from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import model_options, usage

if TYPE_CHECKING:
    from .planner import Call

# Gemini documents 1,120 tokens for a picture by default and 2,240 at its finest resolution.
MOST_TOKENS_OF_A_PICTURE = 2240


@dataclass(frozen=True)
class Ceiling:
    prompt_tokens: int
    completion_tokens: int | None


def ceiling_of(body: dict[str, object]) -> Ceiling:
    """The most tokens a request can be charged for: none is shorter than a byte, and the reply has its own limit."""
    messages = body["messages"]
    pictures = sum(_pictures_in(message.get("content")) for message in messages)
    text = json.dumps(model_options.without_picture(messages))
    limit = body.get("max_tokens")

    return Ceiling(len(text) + pictures * MOST_TOKENS_OF_A_PICTURE, limit if isinstance(limit, int) else None)


def open_request(call: Call, body: dict[str, object]) -> usage.Spend:
    """Note a request that is about to be sent, and return what the turn had spent before it."""
    call.unsettled.append(ceiling_of(body))
    call.is_whole = False

    return usage.spend_of(call)


def close_request(call: Call, spent: usage.Spend) -> None:
    """Settle the request when its cost came, and add what the turn had spent before it.

    A cost in dollars is the vendor's own last word. Token counts may grow until the reply ends, so they are
    only taken from one that arrived whole.
    """
    has_cost = call.cost_usd != spent.cost_usd
    has_counts = call.is_whole and usage.spend_of(call) != spent
    if has_cost or has_counts:
        call.unsettled.pop()
    usage.add_spend(call, spent)


def forget_request(call: Call) -> None:
    """Drop the last request: the service never took it, so it cannot have charged for it."""
    if call.unsettled:
        call.unsettled.pop()


def _pictures_in(content: object) -> int:
    if not isinstance(content, list):
        return 0

    return sum(isinstance(part, dict) and part.get("type") == "image_url" for part in content)
