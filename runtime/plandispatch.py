from __future__ import annotations

import inspect
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from . import look as looking
from .actions import Action
from .axtree import Snapshot
from .closer import points
from .conversation import Conversation
from .look import Picture
from .progress.traversal import Traversal


class Planner(Protocol):
    def plan(self, lang: str, transcript: str, snapshot: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]: ...


@dataclass(frozen=True)
class PlanCall:
    planner: Planner
    lang: str
    transcript: str
    snapshot: Snapshot
    told: list[str]
    given: list[str]
    picture: Picture | None
    short_prompt: str | None
    conversation: Conversation | None
    traversal: Traversal | None
    pending_plan: list[Action] | None
    takes_notes: bool


def accepts_parameter(planner: Planner, name: str) -> bool:
    """Whether the planner's plan method accepts a named parameter."""
    return name in inspect.signature(planner.plan).parameters


def open_plan(call: PlanCall) -> tuple[Iterator[Action], list[Action] | None]:
    """Open the planner turn for this call and return its lines and any pending plan left."""
    if call.traversal is not None:
        return iter((Action("scroll", text="down"),)), call.pending_plan

    if call.pending_plan is not None:
        return iter(call.pending_plan), None

    picture = call.picture
    if picture is not None and call.short_prompt:
        return iter(points.in_the_window(_sight_plan(call, picture, call.short_prompt), picture)), call.pending_plan

    return iter(points.in_the_window(_ordinary_plan(call), picture)), call.pending_plan


def _sight_plan(call: PlanCall, picture: Picture, short_prompt: str) -> Iterator[Action]:
    return call.planner.plan(call.lang, call.transcript, looking.alone(call.snapshot, picture), call.told,
                             [picture.note()], picture=picture.data_url, system=short_prompt)


def _ordinary_plan(call: PlanCall) -> Iterator[Action]:
    picture = call.picture
    if picture is not None and call.conversation is not None and looking.always():
        return call.planner.plan(call.lang, call.transcript, call.snapshot, call.told,
                                 call.given + [picture.note()], conversation=call.conversation,
                                 picture=picture.data_url)

    if picture is not None:
        return call.planner.plan(call.lang, call.transcript, call.snapshot, call.told,
                                 call.given + [picture.note()], picture=picture.data_url)

    if call.conversation is not None:
        return call.planner.plan(call.lang, call.transcript, call.snapshot, call.told, call.given,
                                 conversation=call.conversation)

    if call.takes_notes:
        return call.planner.plan(call.lang, call.transcript, call.snapshot, call.told, call.given)

    return call.planner.plan(call.lang, call.transcript, call.snapshot, call.told)
