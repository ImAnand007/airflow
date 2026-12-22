from __future__ import annotations

import time
from dataclasses import replace

import pytest

from runtime.snapshot import Element, Snapshot
from tests.moving.fakes import scene
from tests.moving.worlds import LiveSession, page

REQUEST = "As soon as the parcel is delivered, press sign"
HOLD = 'wait words "parcel" "delivered"'
CUE_AFTER_IN_SECONDS = 1.2
MOST_SECONDS_TO_ACT = 0.4
SIGN = Element(2, "AXButton", "button", "Sign", frame=[900.0, 300.0, 80.0, 30.0], in_web=True, handle="sign")
BEFORE = page(SIGN, texts=["Orders"])
AFTER = replace(BEFORE, texts=["Orders", "The parcel was delivered to the reception."])
DRAWN_AGAIN = replace(page(replace(SIGN, id=2, label="Notes", handle="notes"),
                           replace(SIGN, id=3, handle="sign again", frame=[900.0, 340.0, 80.0, 30.0])), texts=AFTER.texts)


class Delivery(LiveSession):
    """A pictured page whose words, controls and pixels change some time after the planner was first asked."""

    def __init__(self, *replies: str, after: Snapshot = AFTER) -> None:
        super().__init__(*replies, draw=self._draw, shown=BEFORE)
        self.after, self.cue_at = after, float("inf")
        self.brain.on_asked = self._begin
        self.reader.element_at = self._element_at

    def _begin(self) -> None:
        if self.cue_at == float("inf"):
            self.cue_at = time.monotonic() + CUE_AFTER_IN_SECONDS

    def _draw(self, _: float) -> object:
        return scene((900, 340, 80, 30)) if time.monotonic() >= getattr(self, "cue_at", float("inf")) else scene()

    def _element_at(self, pid: int, x: float, y: float) -> object | None:
        return next((element.handle for element in reversed(self.shown.elements)
                     if element.frame[0] <= x <= element.frame[0] + element.frame[2]
                     and element.frame[1] <= y <= element.frame[1] + element.frame[3]), None)

    def _now(self) -> Snapshot:
        shown = self.after if time.monotonic() >= self.cue_at else BEFORE
        self.shown = self.reader.snapshot = shown

        return replace(shown, stats={})

    def _read_front(self, heard: object) -> Snapshot:
        return self._now()

    def _window_only(self) -> Snapshot:
        return self._now()


def _ran(session: Delivery) -> list[str]:
    return [line for line, *_ in session.ex.ran]


@pytest.mark.parametrize(("lines", "after", "expected"), [
    ("press #2", AFTER, "press #2"), ("press #2", DRAWN_AGAIN, "press #3"), ("key space", AFTER, "key space"),
    ('press button "Sign"', DRAWN_AGAIN, 'press #3'),
])
def test_a_line_runs_on_the_changed_page_a_moment_after_the_words_show(lines: str, after: Snapshot, expected: str) -> None:
    session = Delivery(f"{HOLD}\n{lines}\nlook", "done", after=after)

    session.handle(REQUEST, "en")

    assert _ran(session) == [expected], session.brain.turns[-1]["history"]
    assert 0 <= session.ex.ran[0][2] - session.cue_at <= MOST_SECONDS_TO_ACT


def test_a_timed_line_after_it_counts_from_the_moment_the_words_show() -> None:
    session = Delivery(f"{HOLD}\nwait 0.5\nkey space\nlook", "done")

    session.handle(REQUEST, "en")

    assert 0.5 <= session.ex.ran[0][2] - session.cue_at <= 0.5 + MOST_SECONDS_TO_ACT
