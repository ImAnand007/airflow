from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.perception.meaning import MAX_READS, Recheck
from runtime.revision import located
from runtime.snapshot import Element, Snapshot

APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
LIST = Element(1, "AXOutline", "outline", "Files", handle="list", frame=[0, 0, 100, 100], focused=True)
ROW = Element(2, "AXRow", "row", "alpha", handle="alpha", frame=[0, 0, 100, 20], selected=True)
SAVE = Element(3, "AXButton", "button", "Apply", handle="apply", frame=[0, 120, 40, 20])
FIELD = Element(4, "AXTextField", "textfield", "", handle="field", frame=[0, 0, 100, 20], focused=True, value="alpha")
NEW_FOLDER, TYPE, PRESS = Action("key", text="cmd+shift+n"), Action("type", text="beta"), Action("press", target=3)
SAVE_AS = Action("save", text="~/Documents/note.txt")
SELECT = Action("select_text", text="alpha")


class Guard:
    """A structural guard over an app that keeps saying its content changed while it is read."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons, self.reason = reasons, ""

    def arm(self, snapshot: Snapshot, reads: object) -> None:
        self.reason = self.reasons.pop(0) if self.reasons else ""

    def rejection(self) -> str:
        return self.reason


def screen(*elements: Element, **changes: object) -> Snapshot:
    return Snapshot(**{"app": dict(APP), "window": "Files", "binding": Binding("window"),
                       "elements": [replace(element) for element in elements or (LIST, ROW, SAVE)], **changes})


def settled(action: Action, reads: list[Snapshot], *, before: Snapshot | None = None, reasons: tuple[str, ...] = (),
            last_verb: str = "", stopped: Callable[[], bool] = lambda: False) -> Snapshot | None:
    left = list(reads)
    recheck = Recheck(Guard(list(reasons)), None, lambda: left.pop(0) if len(left) > 1 else left[0], stopped,
                      Action(last_verb) if last_verb else None)

    return recheck.settled(action, before or screen())


@pytest.mark.parametrize("action", [NEW_FOLDER, TYPE, PRESS, SAVE_AS])
def test_an_action_runs_on_a_newer_read_where_it_means_the_same(action: Action) -> None:
    fresh = screen(texts=["12 items"])

    assert settled(action, [fresh], reasons=("content",)) is fresh


def test_an_app_that_never_stops_notifying_is_believed_after_two_equal_reads() -> None:
    reads = [screen(), screen()]

    assert settled(PRESS, reads, reasons=("changed_during_read",) * MAX_READS) is reads[1]


@pytest.mark.parametrize("changed", [
    replace(SAVE, label="Delete all"), replace(SAVE, handle="other", frame=[0, 160, 40, 20]), replace(SAVE, enabled=False),
    replace(SAVE, secure=True), replace(SAVE, selected=True),
])
def test_a_control_that_is_no_longer_the_same_is_not_pressed(changed: Element) -> None:
    assert settled(PRESS, [screen(LIST, ROW, changed)]) is None


@pytest.mark.parametrize("changes", [
    {"dialog": "sheet"}, {"context_menu": True}, {"scope": "sheet"}, {"binding": Binding("other")}, {"binding": None},
    {"app": {**APP, "pid": 8}}, {"stats": {"error": "no front app"}},
])
@pytest.mark.parametrize("action", [NEW_FOLDER, PRESS, SAVE_AS])
def test_another_place_ends_the_action(action: Action, changes: dict) -> None:
    assert settled(action, [screen(**changes)]) is None


@pytest.mark.parametrize("elements", [
    (replace(LIST, focused=False), ROW, SAVE), (replace(LIST, handle="other"), ROW, SAVE),
    (LIST, replace(ROW, label="gamma", handle="gamma"), SAVE),
])
def test_a_key_does_not_follow_a_keyboard_or_a_selection_that_moved(elements: tuple[Element, ...]) -> None:
    assert settled(NEW_FOLDER, [screen(*elements)]) is None


def test_text_waits_for_the_field_the_last_step_opened() -> None:
    editing = screen(replace(LIST, focused=False), ROW, FIELD)
    reads = [screen(), editing, screen(replace(LIST, focused=False), ROW, FIELD)]

    assert settled(TYPE, reads, reasons=("changed_during_read",) * MAX_READS, last_verb="key") is not None
    assert settled(TYPE, [editing, reads[2]], last_verb="press") is reads[2]


def test_enter_does_not_answer_a_dialog_the_last_step_did_not_show() -> None:
    assert settled(Action("key", text="enter"), [screen(dialog="sheet")], last_verb="press") is None


@pytest.mark.parametrize("changes", [
    {"binding": Binding("other")}, {"dialog": "sheet"}, {"elements": [replace(FIELD, handle="another field")]},
])
@pytest.mark.parametrize("action", [Action("key", text="enter"), Action("key", text="cmd+w"), TYPE])
def test_what_follows_text_stays_where_the_text_was_typed(action: Action, changes: dict) -> None:
    assert settled(action, [screen(FIELD), screen(FIELD)], before=screen(FIELD), last_verb="type") is not None
    assert settled(action, [screen(**{"elements": [FIELD], **changes})], before=screen(FIELD), last_verb="type") is None


def test_enter_runs_when_the_text_typed_before_it_arrives_late() -> None:
    reads = [screen(replace(FIELD, value="beta")), screen(replace(FIELD, value="beta"))]

    assert settled(Action("key", text="enter"), reads, before=screen(FIELD), last_verb="type") is reads[1]


def test_words_are_selected_in_the_field_that_keeps_the_keyboard() -> None:
    fresh, unstable = screen(FIELD), ("changed_during_read",) * MAX_READS

    assert settled(SELECT, [fresh], before=screen(FIELD), reasons=unstable) is fresh
    assert settled(SELECT, [fresh], before=screen(FIELD), reasons=unstable, last_verb="focus") is fresh
    assert settled(SELECT, [screen(replace(FIELD, handle="another field"))], before=screen(FIELD)) is None


def test_a_control_is_followed_to_its_new_number() -> None:
    added = Element(3, "AXRow", "row", "beta", handle="beta", frame=[0, 20, 100, 20])
    fresh = screen(LIST, ROW, added, replace(SAVE, id=4))

    assert settled(PRESS, [fresh], reasons=("content",)) is fresh
    assert located(PRESS, screen(), fresh) == replace(PRESS, target=4)


def test_a_line_on_a_point_is_not_judged_by_what_the_window_lists() -> None:
    assert settled(Action("press", target=3, start=(1, 2)), [screen()]) is None


CELL = Element(4, "AXTextArea", "textarea", "", handle="keys", frame=[0, 0, 9, 9], focused=True, in_web=True)
DELETE = Action("key", text="delete")


def test_what_is_written_is_erased_where_the_keyboard_still_is_on_a_page_that_never_rests(
        monkeypatch: pytest.MonkeyPatch) -> None:
    page = screen(CELL, SAVE)

    for last_verb in ("", "press", "key", "type"):
        assert settled(DELETE, [page], before=page, reasons=("content",) * MAX_READS, last_verb=last_verb) is page

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert settled(DELETE, [page], before=page) is None


def test_enter_ends_a_line_of_a_document_that_did_not_change_on_a_page_that_never_rests(
        monkeypatch: pytest.MonkeyPatch) -> None:
    enter, written = Action("key", text="enter"), screen(replace(CELL, value="=SUM(B2:B4)"), SAVE)
    noisy = ("region",) * MAX_READS

    assert settled(enter, [written], before=written, reasons=noisy) is written
    assert settled(enter, [screen(CELL, SAVE)], before=written, reasons=noisy) is None

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert settled(Action("key", text="cmd+enter"), [written], before=written, reasons=noisy) is None
    assert settled(enter, [written], before=written, reasons=noisy) is None


@pytest.mark.parametrize("element", [
    replace(CELL, label="Message Ana"), replace(CELL, role="AXTextField", kind="textfield")])
def test_enter_sends_what_is_written_in_a_page_only_when_it_is_what_was_planned(
        element: Element, monkeypatch: pytest.MonkeyPatch) -> None:
    enter, noisy = Action("key", text="enter"), ("content",) * MAX_READS
    page, rewritten = screen(element, SAVE), screen(replace(element, value="other"), SAVE)

    assert settled(enter, [page], before=page, reasons=noisy) is page
    assert settled(enter, [rewritten], before=page, reasons=noisy) is None
    assert settled(enter, [screen(replace(element, focused=False), SAVE)], before=page, reasons=noisy) is None
    assert settled(enter, [page], before=page, reasons=noisy, last_verb="type") is None

    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert settled(enter, [page], before=page) is None


@pytest.mark.parametrize("fresh", [
    screen(replace(CELL, handle="another"), SAVE), screen(replace(CELL, value="other"), SAVE),
    screen(CELL, SAVE, dialog="sheet"), screen(LIST, ROW, SAVE), screen(replace(LIST), SAVE),
])
def test_nothing_is_erased_where_the_keyboard_or_what_it_holds_is_another(fresh: Snapshot) -> None:
    assert settled(DELETE, [fresh], before=screen(CELL, SAVE)) is None


@pytest.mark.parametrize(("last_verb", "is_strict", "runs"), [
    ("", False, True), ("press", False, False), ("key", False, False), ("", True, False)])
def test_only_the_rows_that_were_selected_when_the_erase_was_planned_are_erased(
        last_verb: str, is_strict: bool, runs: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    rows, noisy = screen(), ("content",) * MAX_READS

    assert (settled(DELETE, [rows], reasons=noisy, last_verb=last_verb) is rows) is runs


@pytest.mark.parametrize("elements", [
    (LIST, replace(ROW, label="gamma", handle="gamma"), SAVE), (LIST, replace(ROW, selected=False), SAVE),
    (LIST, ROW, replace(ROW, id=5, label="beta", handle="beta"), SAVE),
])
def test_another_selection_than_the_planned_one_is_not_erased(elements: tuple[Element, ...]) -> None:
    assert settled(DELETE, [screen(*elements)]) is None


def test_an_erase_with_nothing_selected_in_the_plan_is_not_run_on_a_newer_read() -> None:
    nothing = screen(LIST, replace(ROW, selected=False), SAVE)

    assert settled(DELETE, [nothing], before=nothing) is None


def test_the_words_of_a_page_are_erased_by_an_earlier_plan_although_a_tab_of_it_is_selected() -> None:
    planned, renumbered = screen(CELL, replace(ROW, in_web=True)), screen(replace(CELL, id=9), replace(ROW, in_web=True))

    assert settled(DELETE, [renumbered], before=planned, last_verb="key") is renumbered


@pytest.mark.parametrize("is_strict", [False, True])
def test_a_risky_control_is_pressed_on_a_page_that_never_rests_unless_the_gates_are_on(
        is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.strictness.is_strict", lambda: is_strict)
    risky = screen(LIST, ROW, replace(SAVE, label="Buy"))
    moving = screen(LIST, ROW, replace(SAVE, label="Buy"), texts=["28.86"])

    assert (settled(PRESS, [moving], before=risky, reasons=("content",) * MAX_READS) is moving) is not is_strict


@pytest.mark.parametrize(("now", "runs"), [("Buy at 28.91", True), ("Sell at 28.86", False), ("Buy at market", False)])
def test_a_control_named_by_a_live_figure_is_still_the_same_one(now: str, runs: bool) -> None:
    planned = screen(LIST, ROW, replace(SAVE, label="Buy at 28.86"))

    assert (settled(PRESS, [screen(LIST, ROW, replace(SAVE, label=now))], before=planned) is not None) is runs


def test_a_control_with_another_figure_in_another_place_is_another_one() -> None:
    planned = screen(LIST, ROW, replace(SAVE, label="Item 12"))
    moved = screen(LIST, ROW, replace(SAVE, label="Item 13", frame=[0, 160, 40, 20]))

    assert settled(PRESS, [moved], before=planned) is None


def test_a_page_that_never_rests_is_scrolled() -> None:
    fresh = screen(texts=["28.86"])

    assert settled(Action("scroll", text="down"), [fresh], reasons=("content",)) is fresh


def test_enter_on_a_page_keeps_the_strict_rule_with_the_gates_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    page = screen(replace(LIST, in_web=True), ROW, SAVE)

    assert settled(Action("key", text="shift+enter"), [page], before=page) is None


def test_a_stop_ends_it() -> None:
    assert settled(PRESS, [screen()], stopped=lambda: True) is None


def test_a_read_that_fails_ends_it() -> None:
    def broken() -> Snapshot:
        raise OSError("the app went away")

    assert Recheck(Guard([]), None, broken, lambda: False).settled(PRESS, screen()) is None


def test_a_key_still_reaches_an_app_left_without_a_window_until_it_shows_one() -> None:
    empty = {"elements": [], "binding": None, "stats": {"window": {"error": "no window: cannot complete"}}}

    assert settled(NEW_FOLDER, [screen(**empty), screen(**empty)], before=screen(**empty), last_verb="press") is not None
    assert settled(NEW_FOLDER, [screen()], before=screen(**empty), last_verb="press") is None
    assert settled(TYPE, [screen(**empty)], before=screen(**empty), last_verb="press") is None


@pytest.mark.parametrize(("changes", "runs"), [({}, True), ({"frame": [0, 160, 40, 20]}, False), ({"label": "Other"}, False)])
def test_a_control_that_its_page_draws_again_all_the_time_is_pressed(changes: dict[str, object], runs: bool) -> None:
    drawn_again = [screen(LIST, ROW, replace(SAVE, handle=f"apply {number}", **changes)) for number in range(MAX_READS)]

    assert (settled(PRESS, drawn_again, reasons=("changed_during_read",) * MAX_READS) is not None) is runs
