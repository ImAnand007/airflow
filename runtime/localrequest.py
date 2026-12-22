from __future__ import annotations

from typing import Protocol

import httpx

from . import model_options, picturebudget
from .linegrammar import reply_grammar
from .providers import registry
from .replyframe import read_frame

LOOKING = "look"
# How the lines of the instructions begin that only make sense to a planner that is shown the screen.
LINES_ABOUT_LOOKING = (f"{LOOKING} ", "- Every turn pictures ")


class LocalPlanner(Protocol):
    provider: str
    cloud: bool
    base_url: str
    http: httpx.Client


def fitted(body: dict[str, object], planner: LocalPlanner, was_refused_picture: bool) -> dict[str, object]:
    """The request as a model on this Mac can answer it, and a cloud one as it is.

    A model that reads no pictures is not told to look, and one whose server takes a grammar can write nothing
    but action lines: such a model may otherwise call the verbs as if they were its own tools.

    Args:
        body: The chat completions request.
        planner: The planner that sends it.
        was_refused_picture: Whether the server just turned a picture away in this turn.
    """
    if planner.cloud:
        return body

    can_look = (picturebudget.is_enabled() and not was_refused_picture
                and model_options.supports_picture(planner.provider, str(body["model"])))
    if not can_look:
        body = {**body, "messages": _without_look(body["messages"])}

    vendor = registry.vendor_for(planner.provider)
    if vendor is None or not vendor.takes_grammar:
        return body

    chosen = {name: body[name] for name in vendor.without_thought if name in body}
    frame = read_frame(planner.http, planner.base_url, chosen)
    if frame is None:
        return body

    return {**body, "grammar": reply_grammar(frame, left_out=() if can_look else (LOOKING,))}


def _without_look(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    return [{**message, "content": _lines_without_look(message["content"])} if message["role"] == "system" else message
            for message in messages]


def _lines_without_look(instructions: str) -> str:
    return "\n".join(line for line in instructions.split("\n") if not line.startswith(LINES_ABOUT_LOOKING))
