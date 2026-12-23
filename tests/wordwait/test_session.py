from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from itertools import pairwise

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.result import Result
from runtime.session import Report
from runtime.snapshot import Snapshot
from tests.support.watch_fakes import LIMITS, TURN_SECONDS, TimedPlanner, WatchedPage

REQUEST = "As soon as the parcel is delivered, press sign"
HOLD = 'wait words "parcel" "delivered"'
PREPARED = f"{HOLD}\npress #1"
QUIET = "Orders | Messages"
CUE = "The parcel was delivered to the reception."
DECOY = "The parcel is weighed before it goes out."
CUE_AT, DECOY_AT = 12.0, 5.0
MOST_SECONDS_TO_ACT = 0.4
Shown = Callable[[float, list[str]], str]


class Page(WatchedPage):
    """A watched page that notes when each line ran, when it was read and may change what a read gives."""

    def __init__(self, shown: Shown, *replies: str, then: str = "done",
                 changed: Callable[[float, Snapshot], Snapshot] = lambda now, snapshot: snapshot) -> None:
        super().__init__(TimedPlanner(lambda snapshot, turn: replies[turn] if turn < len(replies) else then), shown)
        self.changed, self.ran_at, self.read_at = changed, [], []
        run = self.ex.run

        def run_and_note(action: Action, snapshot: Snapshot, lang: str, wait: bool = True) -> Result:
            self.ran_at.append(self.reader.now)
            return run(action, snapshot, lang, wait)

        self.ex.run = run_and_note

    def _read_front(self, heard: object) -> Snapshot:
        return self.changed(self.reader.now, super()._read_front(heard))

    def _window_only(self) -> Snapshot:
        self.read_at.append(self.reader.now)
        return super()._window_only()

    def history(self, turn: int) -> str:
        """What the planner was told on a turn of what was done."""
        return "\n".join(self.brain.turns[turn]["history"])

    def ask_it(self) -> Report:
        """Ask for what is done when the cue comes."""
        return self.ask(REQUEST)


def cued(now: float, ran: list[str]) -> str:
    return f"{QUIET} | {CUE}" if now >= CUE_AT else QUIET


def test_the_line_under_the_wait_runs_as_soon_as_its_words_show_with_no_turn_in_between() -> None:
    page = Page(cued, PREPARED)

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT
    assert [moment for moment in page.brain.asked_at if 0 < moment < page.ran_at[0]] == []


def test_the_turn_after_it_tells_what_came_and_that_the_lines_ran() -> None:
    page = Page(cued, f"{PREPARED}\npress #2")

    page.ask_it()

    assert page.ex.ran == ["press #1", "press #2"]
    assert f'{HOLD}   -> came: "{CUE}"\npress #1' in page.history(1) and "press #2" in page.history(1)


def test_the_window_is_read_several_times_a_second_and_no_more() -> None:
    page = Page(cued, PREPARED)

    page.ask_it()

    apart = [later - earlier for earlier, later in pairwise(at for at in page.read_at if at < CUE_AT)]
    assert max(apart) == pytest.approx(0.15) and min(apart) == pytest.approx(0.15)


def test_a_read_that_fails_on_a_missing_part_does_not_end_the_wait() -> None:
    page = Page(cued, PREPARED)
    read, missed = page._window_only, []

    def misses_one() -> Snapshot:
        if page.reader.now > DECOY_AT and not missed:
            missed.append(page.reader.now)
            raise KeyError("AXFrame")
        return read()

    page._window_only = misses_one
    page.ask_it()

    assert missed and page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_a_slow_window_is_left_alone_for_half_of_the_time() -> None:
    page = Page(cued, PREPARED)
    read, began = page._window_only, []

    def read_slowly() -> Snapshot:
        began.append(page.reader.now)
        page.reader.now += 0.3
        return read()

    page._window_only = read_slowly
    page.ask_it()

    assert min(later - earlier for earlier, later in pairwise(at for at in began if at < CUE_AT)) >= 0.6 - 1e-6


def test_other_news_opens_a_turn_that_is_told_the_lines_that_did_not_run() -> None:
    page = Page(lambda now, ran: f"{QUIET} | {DECOY}" if now >= DECOY_AT else QUIET, PREPARED)

    page.ask_it()

    assert page.ex.ran == [] and page.brain.asked_at[1] - DECOY_AT <= MOST_SECONDS_TO_ACT
    assert DECOY in page.history(1) and 'press #1 (button "Control 1")   -> not run' in page.history(1)


def decoy_then_cue(now: float, ran: list[str]) -> str:
    return f"{QUIET} | {DECOY}" if DECOY_AT <= now < CUE_AT else cued(now, ran)


@pytest.mark.parametrize("again", ["wait", PREPARED, HOLD])
def test_after_a_decoy_the_planner_goes_on_waiting_with_the_same_lines(again: str) -> None:
    page = Page(decoy_then_cue, PREPARED, again)

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_what_came_while_the_planner_was_answering_runs_the_line_at_once() -> None:
    page = Page(lambda now, ran: f"{QUIET} | {CUE}" if now >= 0.5 * TURN_SECONDS else QUIET, PREPARED)

    page.ask_it()

    assert page.ex.ran == ["press #1"] and page.ran_at[0] - TURN_SECONDS <= MOST_SECONDS_TO_ACT


def test_words_that_are_already_on_the_screen_open_a_turn_at_once_and_run_nothing() -> None:
    page = Page(lambda now, ran: f"{QUIET} | {CUE}", PREPARED)

    page.ask_it()

    assert page.ex.ran == [] and page.brain.asked_at[1] == pytest.approx(TURN_SECONDS, abs=MOST_SECONDS_TO_ACT)
    assert f'already said "{CUE}"' in page.history(1) and "press #1" in page.history(1)


def test_the_same_words_asked_again_wait_for_another_text_that_has_them() -> None:
    known = "Sign when the parcel is delivered"
    page = Page(lambda now, ran: f"{known} | {cued(now, ran)}", PREPARED, PREPARED)

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_a_text_that_a_read_misses_for_a_moment_is_neither_news_nor_the_cue() -> None:
    known = "Sign when the parcel is delivered"
    page = Page(lambda now, ran: QUIET if 6.0 <= now < 6.5 else f"{known} | {QUIET}", PREPARED, "wait")

    page.ask_it()

    assert page.ex.ran == [] and page.brain.asked_at[2] > LIMITS["wait_ceiling_s"]


def test_a_cue_that_went_and_comes_again_runs_the_line() -> None:
    page = Page(lambda now, ran: QUIET if 3.0 <= now < CUE_AT else f"{QUIET} | {CUE}", PREPARED, "wait", "wait")

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_figures_that_tick_neither_run_the_line_nor_open_a_turn() -> None:
    page = Page(lambda now, ran: f"Parcel delivered in {int(20 - now)} min | {QUIET}", 'wait words "driver" "arrived"\npress #1')

    page.ask_it()

    assert page.ex.ran == [] and page.brain.asked_at[1] >= LIMITS["wait_ceiling_s"]


def test_a_stop_ends_the_wait_and_nothing_runs() -> None:
    page = Page(cued, PREPARED)
    pump = page.reader.pump

    def pump_and_stop(seconds: float) -> None:
        pump(seconds)
        if page.reader.now > 8.0:
            page.ex.stop.set()

    page.reader.pump = pump_and_stop
    report = page.ask_it()

    assert report.stopped and page.ex.ran == [] and page.reader.now < 8.2


def test_the_words_in_another_window_run_nothing() -> None:
    def another(now: float, snapshot: Snapshot) -> Snapshot:
        return replace(snapshot, binding=Binding("other" if now >= CUE_AT else "orders"))

    page = Page(cued, PREPARED, changed=another)

    page.ask_it()

    assert page.ex.ran == [] and "another window" in page.history(1)


def redrawn(now: float, snapshot: Snapshot) -> Snapshot:
    """The page with a new control before the others and all of them made again in another place, once the cue shows."""
    if now < CUE_AT:
        return snapshot
    first, *others = snapshot.elements
    moved = [replace(element, id=element.id + 1, handle=f"again {element.id}", frame=[element.frame[0], 90.0, 30.0, 30.0])
             for element in snapshot.elements]

    return replace(snapshot, elements=[replace(first, label="Notes", handle="new"), *moved])


def test_a_control_that_the_page_drew_again_is_found_by_its_kind_and_name() -> None:
    page = Page(cued, f"{PREPARED}\npress #3", changed=redrawn)

    page.ask_it()

    assert page.ex.ran == ["press #2", "press #4"]


def test_a_control_whose_name_no_longer_tells_it_apart_is_not_pressed() -> None:
    def twice(now: float, snapshot: Snapshot) -> Snapshot:
        again = redrawn(now, snapshot)
        same = [replace(element, label="Control 1") for element in again.elements]
        return replace(again, elements=same) if now >= CUE_AT else again

    page = Page(cued, PREPARED, changed=twice)

    page.ask_it()

    assert page.ex.ran == [] and len(page.brain.turns) > 1


def test_what_the_same_reply_opened_before_the_wait_is_no_cue() -> None:
    page = Page(lambda now, ran: f"{cued(now, ran)} | Log: parcel delivered yesterday" if ran else cued(now, ran),
                f"press #2\n{PREPARED}")

    page.ask_it()

    assert page.ex.ran == ["press #2"] and "already said" in page.history(1)


def test_a_wait_can_be_for_words_that_go() -> None:
    page = Page(lambda now, ran: QUIET if now >= CUE_AT else f"{QUIET} | Loading the board", 'wait gone "loading"\npress #1')

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_a_wait_can_be_for_a_control_that_cannot_be_used_yet() -> None:
    def locked(now: float, snapshot: Snapshot) -> Snapshot:
        first, *others = snapshot.elements
        return replace(snapshot, elements=[replace(first, label="Continue", enabled=now >= CUE_AT), *others])

    page = Page(lambda now, ran: QUIET, 'wait enabled "Continue"\npress #1', changed=locked)

    page.ask_it()

    assert page.ex.ran == ["press #1"] and 0 <= page.ran_at[0] - CUE_AT <= MOST_SECONDS_TO_ACT


def test_the_text_that_came_is_not_told_to_a_planner_that_sees_only_controls() -> None:
    page = Page(cued, PREPARED)
    page.brain.sees_content = False

    page.ask_it()

    assert page.ex.ran == ["press #1"] and "reception" not in page.history(1)
