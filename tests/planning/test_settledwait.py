from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.longtask import AutomaticTurns
from runtime.snapshot import Snapshot
from tests.support.settling import BROWSER_APP, Brain, Hands, Reader, ReplanSession, snapshot

SEND = "send the form"
PLAY = "play a game against the computer"
SLICE = 0.25
FULL_WAIT = 1.0


class TimedHands(Hands):
    def __init__(self, reader: Reader) -> None:
        super().__init__()
        self.reader, self.acted_at = reader, 0.0
        self.fallback = self.risk = None

    def run(self, action, snap, lang, wait=True):
        self.acted_at = self.reader.seconds
        return replace(super().run(action, snap, lang, wait), fallback=self.fallback, risk=self.risk)


class TimedBrain(Brain):
    def __init__(self, replies: list[str], reader: Reader) -> None:
        super().__init__(replies)
        self.reader, self.asked_at, self.pumps_at = reader, [], []

    def plan(self, lang, transcript, snap, history, notes=None):
        self.asked_at.append(self.reader.seconds)
        self.pumps_at.append(len(self.reader.pumps))
        yield from super().plan(lang, transcript, snap, history, notes)


class Page(ReplanSession):
    """A page that shows each word of `later` this long after an action, and keeps the earlier ones until then."""

    def __init__(self, *replies: str, later: tuple[tuple[float, str], ...] = ()) -> None:
        reader = Reader()
        super().__init__(TimedBrain(list(replies), reader), TimedHands(reader), reader, app=BROWSER_APP)
        self.later, self.focused, self.truncated, self.fails_after_a_slice = later, False, None, False
        self.opens_menu = self.closes_menu = False

    def _read_front(self, heard: object) -> Snapshot:
        count, elapsed = len(self.hands.ran), self.reader.seconds - self.hands.acted_at
        words = [f"{word} {count}" for after, word in self.later if count and elapsed >= after]
        if not words and count > 1:
            words = [f"{word} {count - 1}" for _, word in self.later]
        read = snapshot(self.app, ("Send", *words))
        read.elements[0].focused = self.focused and count > 0
        read.context_menu = self.opens_menu and len(words) > 0 or self.closes_menu and not words
        read.stats["window"] = {"truncated": "nodes" if read.context_menu else self.truncated}

        return read

    def _window_only(self) -> Snapshot:
        if self.fails_after_a_slice and self.reader.pumps[-1:] == [SLICE]:
            self.fails_after_a_slice = False
            raise OSError("the window went away")

        return self._read_front(None)

    def waited(self, request: str = SEND) -> float:
        """The time from the first action to the next planner turn."""
        self.handle(request, "en", max_rounds=AutomaticTurns(6))

        return self.brain.asked_at[1] - self.hands.acted_at

    @property
    def pumps_before_second_turn(self) -> list[float]:
        """The waits of the loop until the second planner turn."""
        return self.reader.pumps[:self.brain.pumps_at[1]]

    def seen_next(self) -> list[str]:
        """What the second planner turn was shown."""
        return [element.label for element in self.brain.snaps[1].elements]


def test_a_wait_after_an_effect_that_was_seen_ends_once_the_screen_holds_still() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Sent"),))

    assert SLICE <= page.waited() < 2 * SLICE
    assert page.seen_next() == ["Send", "Sent 1"]


@pytest.mark.parametrize(("line", "fallback", "risk"), [("press #1", None, "send"), ("press #1 5 5", "pixel", None)])
def test_a_wait_after_a_click_the_executor_marks_ends_as_early_once_its_effect_was_seen(
        line: str, fallback: str | None, risk: str | None) -> None:
    page = Page(f"{line}\nwait", "done", later=((0.05, "Sent"),))
    page.hands.fallback, page.hands.risk = fallback, risk

    assert page.waited() < 2 * SLICE


@pytest.mark.parametrize("unseen", ["nothing", "focus", "truncated"])
def test_a_wait_after_an_effect_nobody_saw_is_given_in_full(unseen: str) -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Sent"),) if unseen == "truncated" else ())
    page.focused, page.truncated = unseen == "focus", "nodes" if unseen == "truncated" else None

    assert page.waited() >= FULL_WAIT


@pytest.mark.parametrize("request_text", [SEND, PLAY])
def test_a_wait_that_saw_the_effect_hold_still_is_not_settled_again(request_text: str) -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Sent"),))

    page.waited(request_text)

    assert page.pumps_before_second_turn[-1] == SLICE


def test_a_wait_that_never_saw_the_effect_is_still_settled() -> None:
    page = Page("press #1\nwait", "done")

    page.waited()

    assert page.pumps_before_second_turn[-1] < SLICE


def test_a_read_that_failed_during_the_wait_does_not_count_as_a_still_screen() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Sent"),))
    page.fails_after_a_slice = True

    page.waited()

    assert page.pumps_before_second_turn[-1] < SLICE


def test_a_menu_that_opened_is_an_effect_that_was_seen_though_its_window_is_hardly_read() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "France"),))
    page.truncated, page.opens_menu = "nodes", True

    assert page.waited() < 2 * SLICE


def test_a_menu_that_closed_does_not_say_what_its_item_did() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "France"),))
    page.closes_menu = True

    assert page.waited() >= FULL_WAIT


def test_a_wait_in_a_game_still_waits_for_the_other_side() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Mine"), (0.9, "Theirs")))

    page.waited(PLAY)

    assert page.seen_next() == ["Send", "Mine 1", "Theirs 1"]


def test_a_screen_that_moved_again_during_the_wait_is_settled_before_the_next_turn() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Loading"), (0.3, "One"), (0.33, "Two")))

    page.waited()

    assert page.seen_next() == ["Send", "Loading 1", "One 1", "Two 1"]


def test_a_stop_during_the_short_wait_asks_the_planner_nothing_more() -> None:
    page = Page("press #1\nwait", "done", later=((0.05, "Sent"),))
    pump = page.reader.pump

    def stop_in_the_slice(seconds: float) -> None:
        pump(seconds)
        if seconds >= SLICE:
            page.ex.stop.set()

    page.reader.pump = stop_in_the_slice

    report = page.handle(SEND, "en", max_rounds=AutomaticTurns(6))

    assert report.stopped and len(page.brain.snaps) == 1


def test_a_planner_that_had_to_ask_for_more_time_twice_gets_the_full_wait_again() -> None:
    page = Page("press #1\nwait", "wait", "press #1\nwait", "wait", "press #1\nwait", "done",
                later=((0.05, "Sent"),))

    page.handle(SEND, "en", max_rounds=AutomaticTurns(8))

    assert page.brain.asked_at[-1] - page.hands.acted_at >= FULL_WAIT


def test_a_page_that_loads_after_its_first_effect_still_gets_all_the_time_for_a_quiet_screen() -> None:
    page = Page("press #1\nwait", *["wait"] * 8, "done", later=((0.05, "Loading"), (8.2, "Loaded")))

    report = page.handle(SEND, "en", max_rounds=AutomaticTurns(12))

    assert not report.error
    assert [element.label for element in page.brain.snaps[-1].elements] == ["Send", "Loading 1", "Loaded 1"]
