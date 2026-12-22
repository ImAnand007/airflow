from __future__ import annotations

from dataclasses import replace

from runtime.leftset import MOST_VALUE_CHARACTERS, NOTE, LeftSet
from runtime.snapshot import Element, Snapshot
from tests.planning.test_session_recall import make_session

APP = {"bundle_id": "com.example.settings"}
DIGEST = Element(1, "AXCheckBox", "checkbox", "Weekly digest")
LOCK = Element(2, "AXPopUpButton", "popup", "Lock", value="Never")
NAME = Element(3, "AXTextField", "textfield", "Name")
PLAN = Element(4, "AXRadioButton", "radio", "Pro")


def _screen(*elements: Element, **named) -> Snapshot:
    return Snapshot(app=APP, elements=list(elements), **named)


def _notes_after(*screens: Snapshot) -> list[str]:
    left = LeftSet()
    for screen in screens:
        left.see(screen)

    return left.notes()


def test_what_a_place_was_left_holding_is_told_once_it_is_out_of_view() -> None:
    notes = _notes_after(_screen(DIGEST, LOCK, NAME, PLAN),
                         _screen(replace(DIGEST, selected=True), replace(LOCK, value="5 minutes"),
                                 replace(NAME, value="Ana"), replace(PLAN, selected=True)),
                         _screen())

    assert notes == [NOTE.format(controls='checkbox "Weekly digest" checked; popup "Lock" = "5 minutes"; '
                                          'textfield "Name" = "Ana"; radio "Pro" selected')]


def test_nothing_is_told_of_a_control_in_view_or_left_as_it_was_found() -> None:
    changed = replace(DIGEST, selected=True)

    assert _notes_after(_screen(DIGEST, LOCK), _screen(changed, LOCK)) == []
    assert _notes_after(_screen(DIGEST, LOCK), _screen(changed, LOCK), _screen(DIGEST, LOCK), _screen()) == []


def test_a_menu_or_a_dialog_on_top_does_not_put_the_window_out_of_view() -> None:
    changed = _screen(replace(DIGEST, selected=True))

    for covered in (_screen(context_menu=True), _screen(dialog="sheet"), _screen(scope="sheet")):
        assert _notes_after(_screen(DIGEST), changed, covered) == []


def test_a_secret_and_controls_that_share_a_name_are_never_told() -> None:
    secret, twin = replace(NAME, secure=True), replace(DIGEST, id=9)

    assert _notes_after(_screen(secret, DIGEST, twin),
                        _screen(replace(secret, value="hunter2"), replace(DIGEST, selected=True), twin),
                        _screen()) == []


def test_a_long_text_is_told_by_its_start() -> None:
    (note,) = _notes_after(_screen(NAME), _screen(replace(NAME, value="a" * 500)), _screen())

    assert f'"{"a" * MOST_VALUE_CHARACTERS}"' in note


def _notes_of_a_task(tmp_path, monkeypatch, *, sees_content: bool) -> list[list[str]]:
    link = Element(5, "AXButton", "button", "Next", handle="next")
    before = _screen(replace(DIGEST, handle="digest"), link)
    after = _screen(replace(DIGEST, handle="digest", selected=True), link)
    session, planner, _ = make_session(
        tmp_path, monkeypatch, sees_content=sees_content, screens=[before, after, _screen(link)],
        replies=["long\npress #1\npress #5", "done"])

    session.handle("turn on the digest and go on", "en")

    return planner.notes


def test_a_task_tells_the_planner_what_a_reply_changed_on_a_place_it_left(tmp_path, monkeypatch) -> None:
    notes = _notes_of_a_task(tmp_path, monkeypatch, sees_content=True)

    assert NOTE.format(controls='checkbox "Weekly digest" checked') in notes[1]


def test_a_planner_that_only_sees_controls_is_not_told_what_they_hold(tmp_path, monkeypatch) -> None:
    notes = _notes_of_a_task(tmp_path, monkeypatch, sees_content=False)

    assert not any("Weekly digest" in note for turn in notes for note in turn)
