from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import axtree, reuse, settling
from runtime.actions import Action, parse_line
from runtime.binding import Binding
from runtime.desktopstate.guard import record_revision
from runtime.replanwait import ReplanWait, RoundState
from runtime.screencache import ScreenCache
from runtime.sessionfront import SessionFront
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.settling import Reader

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}
BOARD = Element(1, "AXCanvas", "canvas", "drawn", handle="board", frame=[0.0, 0.0, 300.0, 200.0], in_web=True)
SEND = Element(2, "AXButton", "button", "Send", handle="send", frame=[0.0, 210.0, 40.0, 20.0], in_web=True)
POINT, NAMED = parse_line("press #1 50 50"), parse_line("press #2")
SETTLE_S, REST_OF_THE_REPLY_S, WALK_S = 0.35, 0.25, 0.1


def screen(*texts: str, page: str = "page") -> Snapshot:
    return Snapshot(app=dict(APP), window="Board", elements=[replace(BOARD), replace(SEND)], texts=list(texts),
                    binding=Binding("window", (0,), page))


class Page:
    """A page read at a price, which shows what each action did some time after it."""

    def __init__(self, shows_after: float | None, page: str = "page") -> None:
        self.reader, self.shows_after, self.page = Reader(), shows_after, page
        self.reads = 0

    def now(self) -> float:
        return self.reader.seconds

    def read(self) -> Snapshot:
        has_come = self.shows_after is not None and self.now() >= self.shows_after
        self.reads += 1
        self.reader.advance(WALK_S)

        return screen("sent", page=self.page) if has_come else screen()

    def wait_after(self, *actions: Action, is_direct: bool = True) -> tuple[ReplanWait, float]:
        """What the loop waits once a reply that went on for a moment after these actions ends."""
        state, wait = RoundState(clock=self.now), ReplanWait(SETTLE_S, {}, clock=self.now)
        for action in actions:
            state.record_action(action, None, is_browser=True, snapshot=screen(), is_direct=is_direct)
        self.reader.advance(REST_OF_THE_REPLY_S)

        return wait, wait.finish_round(self.reader, state, cloud=True, stopped=lambda: False, read_window=self.read)


@pytest.mark.parametrize("action", [POINT, Action("key", text="left"), Action("key", text="escape")])
def test_the_rest_of_the_reply_counts_as_waiting_for_what_shows_at_once_or_never(action: Action) -> None:
    _, spent = Page(shows_after=None).wait_after(action)

    assert spent == pytest.approx(SETTLE_S - REST_OF_THE_REPLY_S)


def test_several_plain_keys_count_the_rest_of_the_reply_from_the_last_one() -> None:
    _, spent = Page(shows_after=None).wait_after(Action("key", text="down"), Action("key", text="left"))

    assert spent == pytest.approx(SETTLE_S - REST_OF_THE_REPLY_S)


def test_a_click_that_left_nothing_to_read_waits_only_what_is_left() -> None:
    page = Page(shows_after=None)
    _, spent = page.wait_after(POINT, is_direct=False)

    assert spent == pytest.approx(SETTLE_S - REST_OF_THE_REPLY_S) and page.reads == 0


@pytest.mark.parametrize("actions", [
    (NAMED,), (Action("key", text="enter"),), (Action("key", text="cmd+r"),), (Action("key", text="space"),),
    (Action("key", text="enter"), Action("key", text="down")), (NAMED, Action("key", text="escape")),
    (Action("key", text="down"), NAMED, Action("key", text="down"), POINT)])
def test_a_page_that_may_come_later_keeps_its_whole_wait(actions: tuple[Action, ...]) -> None:
    late = REST_OF_THE_REPLY_S + SETTLE_S - WALK_S
    wait, spent = Page(shows_after=late).wait_after(*actions)

    assert spent >= SETTLE_S - WALK_S and wait.settle_s == SETTLE_S
    assert Page(shows_after=None).wait_after(*actions)[1] >= SETTLE_S


def test_a_change_that_shows_is_still_seen_to_stop() -> None:
    page = Page(shows_after=0.0)
    wait, _ = page.wait_after(POINT)
    still = wait.take_still(is_wanted=True)

    assert page.reads == 2 and still is not None and still.texts == ["sent"]
    assert wait.take_still(is_wanted=True) is None


def test_a_screen_that_showed_nothing_or_that_nobody_wants_is_not_kept() -> None:
    unchanged, _ = Page(shows_after=None).wait_after(NAMED)
    unwanted, _ = Page(shows_after=0.0).wait_after(NAMED)

    assert unchanged.take_still(is_wanted=True) is None
    assert unwanted.take_still(is_wanted=False) is None and unwanted.take_still(is_wanted=True) is None


def test_another_page_that_may_still_be_coming_in_is_read_again() -> None:
    wait, _ = Page(shows_after=0.0, page="another page").wait_after(NAMED)

    assert wait.take_still(is_wanted=True) is None


@pytest.mark.parametrize(("is_still", "page", "is_kept"), [(True, "page", True), (False, "page", False), (True, "another", False)])
def test_the_look_that_ended_a_wait_is_kept_when_the_same_page_held_still(
        is_still: bool, page: str, is_kept: bool) -> None:
    reader, state, look = Reader(), RoundState(), screen("sent", page=page)
    state.record_action(NAMED, None, is_browser=True, snapshot=screen())
    state.begin_wait(screen("sent"), awaits_others=False)
    state.rest(is_still, look)
    wait = ReplanWait(SETTLE_S, {}, clock=lambda: reader.seconds)

    spent = wait.finish_round(reader, state, cloud=True, stopped=lambda: False)

    assert (wait.take_still(is_wanted=True) is look) is is_kept
    assert (spent == 0.0) is is_still


def test_a_screen_that_goes_on_moving_is_given_the_whole_wait() -> None:
    waits = settling.Waits(poll_s=0.01, quiet_s=0.03, watch_quiet_s=0.08, first_s=0.3, maximum_s=SETTLE_S, unchanged_s=0.0)
    reader, numbers = Reader(), iter(range(1000))

    settled = settling.read_until_still(lambda: screen(f"row {'x' * next(numbers)}"), 0, waits,
                                        clock=lambda: reader.seconds, pump=reader.pump, stopped=lambda: False)

    assert settled.seconds == pytest.approx(SETTLE_S) and not settled.is_still


class Front(SessionFront):
    def __init__(self, watches: ScreenCache | None) -> None:
        self.reader, self.watches = Reader(), watches
        self.new = screen("read again")

    def _read_front(self, heard: object) -> Snapshot:
        return self.new

    def after(self, still: Snapshot | None) -> Snapshot:
        return self._read_after(still, None)


def test_the_read_that_saw_the_screen_come_to_rest_is_the_read_of_the_next_turn() -> None:
    still = screen("sent")

    assert Front(None).after(still) is still


@pytest.mark.parametrize("changes", [
    {"stats": {"window": {"truncated": "nodes"}}}, {"stats": {"window": {"error": "no window"}}}, {"context_menu": True}])
def test_a_read_cut_short_or_under_a_menu_is_taken_again(changes: dict) -> None:
    front = Front(None)

    assert front.after(replace(screen("sent"), **changes)) is front.new and front.after(None) is front.new


def test_a_read_is_taken_again_where_the_next_one_must_follow_a_menu_or_the_whole_page() -> None:
    front, still = Front(None), screen("sent")

    with axtree.whole_page():
        assert front.after(still) is front.new

    axtree.note_context_menu("owner")
    try:
        assert front.after(still) is front.new
    finally:
        axtree.forget_context_menu()
    assert front.after(still) is still


def test_no_read_is_kept_while_reads_are_not_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reuse, "is_enabled", lambda: False)
    front = Front(None)

    assert front.after(screen("sent")) is front.new


@pytest.mark.parametrize("notice", ["during the read", "after the read"])
def test_a_window_that_said_it_changed_since_is_read_again(notice: str) -> None:
    streams = Streams()
    front = Front(ScreenCache(make_observer=streams))
    still, quiet = screen("sent"), screen("sent")
    record_revision(quiet, front.watches.watch(APP["pid"]))
    assert front.after(quiet) is quiet

    record_revision(still, front.watches.watch(APP["pid"]), is_stale=notice == "during the read")
    if notice == "after the read":
        streams.latest().emit("AXValueChanged")

    assert front.after(still) is front.new
