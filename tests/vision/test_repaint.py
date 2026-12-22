from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import hitcheck
from runtime.actions import Action, parse_line
from runtime.binding import Binding
from runtime.desktopstate.guard import record_revision
from runtime.perception.regions import regions_for
from runtime.perception.repaint import Repaint
from runtime.perception.turn import VisualTurn
from runtime.result import Result
from runtime.revision import NOTHING_CAME, why_stale
from runtime.screencache import ScreenCache
from runtime.snapshot import Element, Snapshot
from tests.actions.test_glides import FakeReader
from tests.support.editor import TurnScreen, WatchFactory, view
from tests.support.revisions import Streams
from tests.support.vision_capture import BOARD, PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

APP = {"name": "Browser", "bundle_id": "org.example.browser", "pid": 3}
PAGE = Binding("window", (0,), "page", "https://board.example.org/")
FIRST, SECOND = Action("press", target=1), Action("press", target=2)


def square(number: int, name: str) -> Element:
    return Element(number, "AXButton", "button", name, frame=[10.0 * number, 5.0, 8.0, 8.0], handle=name, in_web=True)


class Board:
    def __init__(self, uncovered: bool = True) -> None:
        self.streams = Streams()
        self.cache = ScreenCache(make_observer=self.streams)
        self.factory = WatchFactory()
        self.turn = VisualTurn(lambda: False, self.factory, self.cache, Repaint(lambda element, snapshot: uncovered))
        self.before = self.read()
        self.turn.arm(self.before, self.cache)
        self.turn.begin(TurnScreen(), self.before, view())

    def read(self, **changes: object) -> Snapshot:
        squares = [square(1, "origin"), replace(square(2, "destination"), **changes)]
        snapshot = Snapshot(APP, "Board", squares, binding=PAGE)
        record_revision(snapshot, self.cache.watch(APP["pid"]))

        return snapshot

    def second(self, last: Action | None = FIRST, **changes: object) -> Snapshot | None:
        """What the second press may run on after the place it goes to was drawn again."""
        now = self.read()
        if last is not None:
            self.turn.after_step(last, self.before, now)
        self.factory.watches[-1].changed_regions.add((20.0, 5.0, 8.0, 8.0))

        return self.turn.confirmed(SECOND, now, None, lambda: self.read(**changes))


def test_a_press_runs_on_the_place_the_press_before_it_lit_up() -> None:
    assert Board().second() is not None


ANOTHER = {"handle": "another", "frame": [400.0, 400.0, 30.0, 30.0]}


@pytest.mark.parametrize("last", [None, Action("key", text="tab"), Action("scroll", text="down")])
def test_a_place_redrawn_by_anything_takes_the_press_while_its_control_is_the_same(last: Action | None) -> None:
    assert Board().second(last) is not None
    assert Board().second(last, **ANOTHER) is None
    assert Board(uncovered=False).second(last) is None


@pytest.mark.parametrize("changes", [
    {"label": "Delete all"}, ANOTHER, {"enabled": False}, {"selected": True}, {"value": "taken"},
])
def test_a_place_that_is_no_longer_the_same_is_refused(changes: dict) -> None:
    assert Board().second(**changes) is None


class Noisy(Board):
    """A page that never stops saying that something in it changed."""

    def __init__(self, is_open: bool = True, is_stale: bool = True) -> None:
        super().__init__()
        self.turn = VisualTurn(lambda: False, self.factory, self.cache,
                               Repaint(is_open_point=lambda action, snapshot, origin: is_open))
        surface = Element(9, "AXWebArea", "canvas", "", frame=[0.0, 0.0, 100.0, 100.0], handle="page", in_web=True)
        self.page = Snapshot(APP, "Board", [surface], binding=PAGE)
        record_revision(self.page, self.cache.watch(APP["pid"]), is_stale=is_stale)
        self.turn.arm(self.page, self.cache)
        self.turn.begin(TurnScreen(), self.page, view())

    def on_point(self, line: str = "press #9 50 50") -> Snapshot | None:
        return self.turn.confirmed(parse_line(line), self.page, None, lambda: self.page)


@pytest.mark.parametrize("line", ["press #9 50 50", "open #9 50 50", "menu #9 50 50"])
def test_a_click_on_a_point_runs_while_its_place_looks_the_same_on_a_page_that_never_rests(
        line: str, monkeypatch: pytest.MonkeyPatch) -> None:
    board, named = Noisy(), Noisy(is_open=False)

    assert board.on_point(line) is board.page and named.on_point(line) is named.page

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert Noisy().on_point(line) is not None and Noisy(is_open=False).on_point(line) is None


@pytest.mark.parametrize("line", ["menu #9 50 50", "drag #9 50 50 80 80"])
@pytest.mark.parametrize(("notice", "runs"), [
    ("AXValueChanged", True), ("AXMainWindowChanged", True), ("AXSheetCreated", False)])
def test_a_line_on_a_point_runs_where_its_place_looks_the_same_whatever_else_changed_on_the_page(
        line: str, notice: str, runs: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    board, strict = Noisy(is_stale=False), Noisy(is_stale=False)
    for each in (board, strict):
        each.streams.latest().emit(notice)

    assert (board.on_point(line) is board.page) is runs

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert strict.on_point("drag #9 50 50 80 80") is None


@pytest.mark.parametrize(("is_strict", "is_redrawn", "runs"), [
    (False, False, True), (False, True, False), (True, False, False)])
def test_a_drag_runs_where_the_picture_looks_as_planned_although_the_window_was_renamed(
        is_strict: bool, is_redrawn: bool, runs: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    board = Noisy()
    record_revision(board.page, board.cache.watch(APP["pid"]))
    board.turn.arm(board.page, board.cache)
    board.streams.latest().emit("AXTitleChanged")
    drag = Action("drag", target=9, start=(20, 20), end=(20, 60))
    if is_redrawn:
        board.factory.watches[-1].changed_regions.update(regions_for(drag, board.page))

    ran = board.turn.confirmed(drag, board.page, None, lambda: board.page)

    assert board.turn.reason.startswith("structure_window")
    assert (ran is board.page) is runs


@pytest.mark.parametrize("line", ["press #9 50 50", "menu #9 50 50", "drag #9 50 50 80 80"])
def test_a_line_on_a_point_that_is_asked_for_again_after_a_refusal_runs(
        line: str, monkeypatch: pytest.MonkeyPatch) -> None:
    board, strict = Noisy(), Noisy()
    for each in (board, strict):
        each.factory.watches[-1].changed_regions.add((26.0, 26.0, 48.0, 48.0))

    assert board.on_point(line) is None and board.on_point(line) is board.page
    assert strict.on_point(line) is None
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert strict.on_point(line) is None


def test_another_line_on_a_point_is_not_the_one_that_was_refused() -> None:
    board = Noisy()
    board.factory.watches[-1].changed_regions.add((26.0, 26.0, 48.0, 48.0))

    assert board.on_point("menu #9 50 50") is None
    assert board.on_point("press #9 50 50") is None


def test_a_click_on_a_point_is_refused_when_its_place_changed_too() -> None:
    board = Noisy()
    board.factory.watches[-1].changed_regions.add((26.0, 26.0, 48.0, 48.0))

    assert board.on_point() is None


@pytest.mark.parametrize("is_lost", [False, True])
def test_a_click_goes_back_to_a_place_that_the_clicks_before_it_redrew_on_a_page_that_never_rests(is_lost: bool) -> None:
    board = Noisy()
    watch = board.factory.watches[-1]
    board.turn.after_step(Action("press", target=9, start=(20, 20)), board.page, board.page)
    watch.changed_regions.add((26.0, 26.0, 48.0, 48.0))
    watch.lost = is_lost

    assert (board.on_point() is None) is is_lost


@pytest.mark.parametrize(("is_drawn", "is_listed", "runs"), [
    (True, False, True), (False, True, True), (False, False, False)])
def test_a_click_on_a_point_waits_for_a_new_plan_when_the_click_before_it_did_nothing(
        is_drawn: bool, is_listed: bool, runs: bool) -> None:
    board = Noisy()
    board.factory.watches[-1].moves = is_drawn
    after = replace(board.page, texts=["Moves: 1"] if is_listed else [])
    board.turn.after_step(Action("press", target=9, start=(20, 20)), board.page, after)

    assert (board.on_point() is not None) is runs
    assert runs or why_stale(board.turn.reason) == NOTHING_CAME


def test_a_place_with_something_over_it_is_refused() -> None:
    assert Board(uncovered=False).second() is None


def test_the_middle_of_the_element_is_what_is_asked() -> None:
    element = square(2, "destination")
    snapshot = Snapshot(APP, "Board", [element], binding=PAGE)
    reader = FakeReader({"destination": {"AXRole": "AXButton"}, "cover": {"AXRole": "AXButton"}})
    is_uncovered = hitcheck.center_check(reader)

    reader.ax.hit = "destination"
    assert is_uncovered(element, snapshot)
    reader.ax.hit = "cover"
    assert not is_uncovered(element, snapshot)
    assert not is_uncovered(replace(element, frame=None), snapshot)


class HitReader(PictureReader):
    cover: str | None = None

    def element_at(self, pid: int, x: float, y: float) -> object | None:
        """The cover, or the square whose place the point is in."""
        inside = (square.handle for square in self.snapshot.elements
                  if square.frame[0] <= x < square.frame[0] + square.frame[2])

        return self.cover or next(inside, None)


class LightingHands(Hands):
    def run(self, action: Action, snapshot: Snapshot, lang: str) -> Result:
        """Light up the second square when the first one is pressed."""
        if action.target == 1:
            self.pixels.image.paste("yellow", (400, 200, 500, 300))

        return super().run(action, snapshot, lang)


@pytest.mark.parametrize(("cover", "turns", "ran"), [(None, 1, ["press #1", "press #2"]), ("cover", 2, ["press #1"])])
def test_two_presses_of_one_reply_take_one_turn(cover: str | None, turns: int, ran: list[str]) -> None:
    squares = [Element(number, "AXButton", "button", f"Square {number}", handle=f"square {number}", in_web=True,
                       frame=[100.0 * number, 100.0, 50.0, 50.0]) for number in (1, 2)]
    window = Snapshot(APP, "Board", squares, binding=BOARD)
    pixels, reader = pixels_for(window), HitReader(window)
    reader.cover = cover
    hands, planner = LightingHands(pixels), Planner(["press #1\npress #2\ndone", "done"])
    session = LocalSession(planner, hands, reader, log=lambda *_: None, watch_factory=lambda: None, settle_s=0)
    session.picture_request = picture_request(reader, pixels, lambda: True)

    session.handle("move the piece", "en")

    assert hands.ran == ran
    assert len(planner.turns) == turns


@pytest.mark.parametrize(("kind", "label", "runs"), [
    ("table", "Sheet", True), ("cell", "B5", True), ("textarea", "", True), ("textarea", "Message Ana", False)])
def test_enter_follows_what_was_typed_in_a_cell_although_the_table_was_drawn_again(kind: str, label: str,
                                                                                     runs: bool) -> None:
    board = Board()
    grid = Element(3, "AXTable", kind, label, frame=[20.0, 5.0, 8.0, 8.0], handle="grid", focused=True, in_web=True)
    now = replace(board.read(), elements=[grid])
    record_revision(now, board.cache.watch(APP["pid"]))
    board.turn.after_step(Action("type", text="1250"), now, now)
    board.factory.watches[-1].changed_regions.add((20.0, 5.0, 8.0, 8.0))

    ran = board.turn.confirmed(Action("key", text="enter"), now, None, lambda: replace(now, texts=["1250"]))

    assert (ran is not None) is runs


@pytest.mark.parametrize("key", ["enter", "delete"])
def test_a_first_key_goes_to_the_document_of_a_page_that_is_drawn_again_with_the_same_text(key: str) -> None:
    board = Board()
    cell = Element(3, "AXTextArea", "textarea", "B5", frame=[20.0, 5.0, 8.0, 8.0], handle="grid", focused=True,
                   in_web=True, value="=SUM(B2:B4)")
    now = replace(board.read(), elements=[cell])
    record_revision(now, board.cache.watch(APP["pid"]))
    board.turn.arm(now, board.cache)
    board.factory.watches[-1].changed_regions.add((20.0, 5.0, 8.0, 8.0))

    ran = board.turn.confirmed(Action("key", text=key), now, None, lambda: replace(now, texts=["Saved"]))

    assert ran is not None


@pytest.mark.parametrize("key", ["enter", "tab"])
def test_the_key_that_closes_a_cell_follows_its_text_although_the_box_of_the_cell_is_named_again(key: str) -> None:
    board = Board()
    cell = Element(3, "AXTextArea", "textarea", "B1", frame=[20.0, 5.0, 8.0, 8.0], handle="grid", focused=True,
                   in_web=True)
    now = replace(board.read(), elements=[cell])
    record_revision(now, board.cache.watch(APP["pid"]))
    board.turn.after_step(Action("type", text="1250"), now, now)
    board.factory.watches[-1].changed_regions.add((20.0, 5.0, 8.0, 8.0))
    renamed = replace(now, elements=[replace(cell, label="")])

    assert board.turn.confirmed(Action("key", text=key), now, None, lambda: renamed) is not None
