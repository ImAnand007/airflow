from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL
from runtime.intelligence.policy import Policy
from runtime.researchnote import matches_request
from tests.planning.test_adaptive import Gateway, POLICY, TERRA

COMPLEX_REASONING = {"effort": "low"}
PLAIN_REASONING = {"enabled": False}
SAME_MODEL_POLICY = replace(
    POLICY, complex_model=DEFAULT_MODEL, visual_model=DEFAULT_MODEL, recovery_model=DEFAULT_MODEL
)
HARD = Snapshot(
    app={"name": "X", "bundle_id": "x"},
    window="W",
    elements=[Element(1, "AXSlider", "slider", "Red")],
)
PLAIN = Snapshot(
    app={"name": "X", "bundle_id": "x"},
    window="W",
    elements=[Element(1, "AXButton", "button", "Blue")],
)


def send(gateway: Gateway, conversation: Conversation, transcript: str, snap: Snapshot | None,
         picture: str | None = None, language: str = "en") -> dict[str, object]:
    list(gateway.dispatch.plan(language, transcript, snap, [], conversation=conversation, picture=picture))
    return json.loads(gateway.requests[-1].content)


def models(gateway: Gateway) -> list[str]:
    return [json.loads(request.content)["model"] for request in gateway.requests]


def test_a_hard_control_keeps_the_complex_route_and_cache_prefix_when_it_disappears(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    conversation = Conversation("system")
    try:
        first = send(gateway, conversation, "press Red", HARD)
        second = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert models(gateway) == [TERRA, TERRA]
    assert first["reasoning"] == second["reasoning"] == COMPLEX_REASONING
    assert second["messages"][:len(first["messages"])] == first["messages"]
    assert conversation.rounds == 2


def test_an_ordinary_route_can_upgrade_to_complex_and_restart_the_exchange(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    conversation = Conversation("system")
    try:
        ordinary = send(gateway, conversation, "press Blue", PLAIN)
        complex_turn = send(gateway, conversation, "press Red", HARD)
        continued = send(gateway, conversation, "press Red", PLAIN)
    finally:
        gateway.close()

    assert models(gateway) == [DEFAULT_MODEL, TERRA, TERRA]
    assert ordinary["reasoning"] == PLAIN_REASONING
    assert complex_turn["reasoning"] == continued["reasoning"] == COMPLEX_REASONING
    assert len(complex_turn["messages"]) == 2
    assert "press Blue" not in str(complex_turn["messages"])
    assert continued["messages"][:len(complex_turn["messages"])] == complex_turn["messages"]
    assert conversation.rounds == 2


def test_a_conversation_reset_ends_the_sticky_complex_route(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    conversation = Conversation("system")
    try:
        send(gateway, conversation, "press Red", HARD)
        conversation.reset()
        ordinary = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert models(gateway) == [TERRA, DEFAULT_MODEL]
    assert ordinary["reasoning"] == PLAIN_REASONING
    assert len(ordinary["messages"]) == 2


@pytest.mark.parametrize(("language", "transcript"), [
    ("en", "Research solar panels to write in the note."),
    ("es", "Investigá la energía solar para escribir en la nota."),
])
def test_recognized_research_note_requests_are_always_complex(
    tmp_path: Path, language: str, transcript: str
) -> None:
    assert matches_request(transcript, language)
    gateway = Gateway(tmp_path / "usage", POLICY)
    conversation = Conversation("system")
    try:
        body = send(gateway, conversation, transcript, None, language=language)
    finally:
        gateway.close()

    assert body["model"] == TERRA
    assert body["reasoning"] == COMPLEX_REASONING


def test_a_picture_turn_does_not_keep_the_complex_route(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", SAME_MODEL_POLICY)
    conversation = Conversation("system")
    try:
        first = send(gateway, conversation, "press Red", HARD)
        picture = send(gateway, conversation, "press Blue", None, picture="fake")
        ordinary = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert first["reasoning"] == picture["reasoning"] == COMPLEX_REASONING
    assert ordinary["reasoning"] == PLAIN_REASONING
    assert models(gateway) == [DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL]


def test_a_recovery_turn_does_not_keep_the_complex_route(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", SAME_MODEL_POLICY)
    conversation = Conversation("system")
    try:
        first = send(gateway, conversation, "press Red", HARD)
        gateway.dispatch.escalate(ESCALATION_MODEL)
        recovery = send(gateway, conversation, "press Blue", PLAIN)
        gateway.dispatch.restore()
        ordinary = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert first["reasoning"] == recovery["reasoning"] == COMPLEX_REASONING
    assert ordinary["reasoning"] == PLAIN_REASONING
    assert models(gateway) == [DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL]


@pytest.mark.parametrize("changed_policy", [
    replace(SAME_MODEL_POLICY, model=DEFAULT_MODEL),
    replace(SAME_MODEL_POLICY, complex_model="", reasoning=False),
])
def test_a_manual_or_non_eligible_turn_does_not_keep_the_complex_route(
    tmp_path: Path, changed_policy: Policy
) -> None:
    gateway = Gateway(tmp_path / "usage", SAME_MODEL_POLICY)
    conversation = Conversation("system")
    try:
        first = send(gateway, conversation, "press Red", HARD)
        gateway.dispatch.controls = replace(gateway.dispatch.controls, policy=changed_policy)
        changed = send(gateway, conversation, "press Blue", PLAIN)
        gateway.dispatch.controls = replace(gateway.dispatch.controls, policy=SAME_MODEL_POLICY)
        ordinary = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert first["reasoning"] == COMPLEX_REASONING
    assert changed["reasoning"] == ordinary["reasoning"] == PLAIN_REASONING
    assert models(gateway) == [DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL]


def test_a_priority_profile_still_keeps_the_complex_route(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", SAME_MODEL_POLICY)
    conversation = Conversation("system")
    try:
        first = send(gateway, conversation, "press Red", HARD)
        gateway.dispatch.controls = replace(
            gateway.dispatch.controls, policy=replace(SAME_MODEL_POLICY, profile="fast")
        )
        changed = send(gateway, conversation, "press Blue", PLAIN)
    finally:
        gateway.close()

    assert first["reasoning"] == changed["reasoning"] == COMPLEX_REASONING
    assert models(gateway) == [DEFAULT_MODEL, DEFAULT_MODEL]
