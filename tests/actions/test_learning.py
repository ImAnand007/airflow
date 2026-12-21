from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from runtime import capabilities, wire
from runtime.background import Delivery, deliver
from runtime.command_owner import CommandOwner
from runtime.effects import Effect
from runtime.historyclear import HISTORY_BUSY_MESSAGE, handle_history_clear

from .background_fakes import (NOTES, PRESS, TYPING, FakeAX, FakeEvents, a_button, a_field,
                               ports, press_request, typing_request)

GENERAL_FAILURE = -25200
MAIL_BUNDLE_ID = "com.apple.Mail"
TEXT_CONTENTS = "private contents"


class FakeClock:
    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds


@pytest.fixture(autouse=True)
def fake_clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    capabilities.use_clock(fake)
    try:
        yield fake
    finally:
        capabilities.use_clock(time.monotonic)


class HistoryLive:
    def __init__(self) -> None:
        self.command_owner = CommandOwner()
        self.entries = 4

    def clear_history(self) -> int:
        return self.entries


class RefusingEvents(FakeEvents):
    def type_text(self, text: str, pid: int) -> bool:
        return False


def test_a_learned_exclusion_expires(fake_clock: FakeClock) -> None:
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")

    fake_clock.seconds += capabilities.EXCLUSION_SECONDS

    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")


def test_an_expired_strategy_is_tried_again_by_background_delivery(fake_clock: FakeClock) -> None:
    ax = FakeAX()
    a_button(ax)
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = GENERAL_FAILURE
    events = FakeEvents()

    deliver(press_request(), ports(ax, events))
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")

    ax.AS.problem = 0
    ax.AS.effect = lambda handle, action: ax.nodes["b"].update(AXTitle="Listo")
    skipped = deliver(press_request(), ports(ax, events))
    assert skipped.via == "pid-events"
    assert ax.AS.performed == [("b", "AXPress")]

    fake_clock.seconds += capabilities.EXCLUSION_SECONDS
    retried = deliver(press_request(), ports(ax, events))

    assert retried == Delivery("ax-press", True, effect=Effect.VERIFIED)
    assert ax.AS.performed == [("b", "AXPress"), ("b", "AXPress")]


def test_a_repeated_failure_extends_the_exclusion(fake_clock: FakeClock) -> None:
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")
    fake_clock.seconds = capabilities.EXCLUSION_SECONDS - 10.0
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")

    fake_clock.seconds = capabilities.EXCLUSION_SECONDS + 10.0
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")

    fake_clock.seconds += capabilities.EXCLUSION_SECONDS
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")


def test_exclusions_are_isolated_by_app_operation_and_strategy() -> None:
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")

    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")
    assert not capabilities.was_unverified(MAIL_BUNDLE_ID, PRESS, "ax-press")
    assert not capabilities.was_unverified(NOTES.bundle_id, TYPING, "ax-press")
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "pid-events")


def test_history_clear_forgets_learned_exclusions_through_the_command_handler() -> None:
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")
    capabilities.mark_unverified(MAIL_BUNDLE_ID, TYPING, "ax-insert")
    sent: list[object] = []

    handle_history_clear(HistoryLive(), sent.append)

    assert sent == [wire.HistoryCleared(4)]
    assert not capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")
    assert not capabilities.was_unverified(MAIL_BUNDLE_ID, TYPING, "ax-insert")


def test_history_clear_keeps_exclusions_when_the_live_session_is_busy() -> None:
    live = HistoryLive()
    assert live.command_owner.try_acquire(object())
    capabilities.mark_unverified(NOTES.bundle_id, PRESS, "ax-press")
    sent: list[object] = []

    handle_history_clear(live, sent.append)

    assert sent == [wire.Error(HISTORY_BUSY_MESSAGE, False)]
    assert capabilities.was_unverified(NOTES.bundle_id, PRESS, "ax-press")


def test_final_typing_failure_does_not_teach_a_fallback_or_save_text() -> None:
    ax = FakeAX()
    a_field(ax, value="hola")
    ax.refusals["AXSelectedText"] = GENERAL_FAILURE

    outcome = deliver(typing_request(TEXT_CONTENTS), ports(ax, RefusingEvents()))

    assert outcome.is_final and not outcome.ok and outcome.via == "pid-events"
    assert not capabilities.was_unverified(NOTES.bundle_id, TYPING, "pid-events")
    assert TEXT_CONTENTS not in repr(capabilities._EXCLUSIONS)


def test_learned_press_exclusion_records_only_the_strategy_and_app() -> None:
    ax = FakeAX()
    a_button(ax)
    ax.nodes["b"]["AXTitle"] = TEXT_CONTENTS
    ax.AS.actions["b"] = ["AXPress"]
    ax.AS.problem = GENERAL_FAILURE
    deliver(press_request(), ports(ax, FakeEvents()))

    assert list(capabilities._EXCLUSIONS) == [(NOTES.bundle_id, PRESS, "ax-press")]
    assert TEXT_CONTENTS not in repr(capabilities._EXCLUSIONS)


def test_learned_exclusions_stay_bounded() -> None:
    for index in range(capabilities.MAX_EXCLUSIONS + 10):
        capabilities.mark_unverified(f"example.app{index}", PRESS, "ax-press")

    assert len(capabilities._EXCLUSIONS) == capabilities.MAX_EXCLUSIONS
    assert not capabilities.was_unverified("example.app0", PRESS, "ax-press")
