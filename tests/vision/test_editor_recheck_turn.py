from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.desktopstate import NotificationMetadata
from runtime.snapshot import Snapshot
from tests.support.editor import (
    ENTER,
    FOCUS,
    REGION,
    SELECT_ALL,
    TYPE,
    WINDOW,
    Scenario,
    confirm,
    editor,
    typed,
)

BROWSER = {"name": "Browser", "bundle_id": "com.apple.Safari", "pid": 3}
WEB_BINDING = Binding("notes", (), "page", "https://example.org/")


def test_enter_after_verified_native_edit_uses_a_stable_region_refresh() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == [REGION]


@pytest.mark.parametrize("action", [SELECT_ALL, FOCUS])
def test_editor_follow_up_after_verified_edit_uses_a_strict_content_refresh(action: Action) -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, action, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == [REGION]


@pytest.mark.parametrize("action", [SELECT_ALL, FOCUS])
def test_editor_follow_up_with_a_proven_caret_blink_uses_the_caret_recheck(action: Action) -> None:
    scenario = Scenario()
    scenario.watch.only_caret_result = True
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, action, after, fresh)

    assert confirmed is fresh
    assert scenario.watch.stable_regions == []
    assert REGION in scenario.watch.caret_regions


def test_enter_after_a_content_notification_still_uses_a_strict_refresh() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.streams.latest().emit("AXValueChanged", NotificationMetadata(window=WINDOW))
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is fresh


@pytest.mark.parametrize(("previous", "action_text", "result"), [
    ("Sample body", "Heading", "HeadingSample body"),
    ("draft note", " sample", " sampledraft note"),
    ("draft", "dr", "drdraft"),
    ("hello world", "big ", "big hello world"),
])
def test_edit_readback_accepts_a_prefix_insertion(previous: str, action_text: str, result: str) -> None:
    scenario = Scenario(element=editor(value=previous))
    action = Action("type", target=2, text=action_text)
    after = typed(scenario, action, result)

    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value=result))
    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is not None


def test_enter_recovery_accepts_a_heading_before_the_existing_body() -> None:
    scenario = Scenario(element=editor(value="Sample body"))
    after = typed(scenario, TYPE, "HeadingSample body")
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    assert confirm(scenario, ENTER, after, fresh) is fresh


def test_enter_recovery_rejects_a_heading_appended_after_the_body() -> None:
    scenario = Scenario(element=editor(value="Sample body"))
    after = typed(scenario, TYPE, "Sample bodyHeading")
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="Sample bodyHeading"))

    assert confirm(scenario, ENTER, after, fresh) is None
    assert scenario.watch.stable_regions == []


@pytest.mark.parametrize(("previous", "action_text", "result"), [
    ("Sample body", "Heading", "Sample bodyHeading"),
    ("draft note", " sample", "draft sample note"),
    ("draft", " sample", "draft sample"),
    ("draft", " sample", "unrelated"),
    ("draft", " sample", "draft sample!"),
    ("draft note", " big", "draft big note!"),
    ("draft", " sample", "draft samp"),
    ("draft", " ", "draft!"),
    ("x" * 75, " sample", "x" * 75 + " sample"),
])
def test_enter_rejects_a_missing_or_inexact_edit_readback(previous: str, action_text: str, result: str) -> None:
    scenario = Scenario(element=editor(value=previous))
    action = Action("type", target=2, text=action_text)
    after = typed(scenario, action, result)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value=result))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None
    assert scenario.watch.stable_regions == []


@pytest.mark.parametrize("change", ["post_type", "fresh_read"])
def test_enter_rejects_a_lossy_native_value_even_when_display_text_matches(change: str) -> None:
    scenario = Scenario(element=editor(value="draft sample"))
    lossy = replace(scenario.editor, has_lossy_value=True)
    if change == "post_type":
        after = typed(scenario, TYPE, "draft sample", element=lossy)
        fresh = scenario.snapshot(editor_element=replace(lossy, value="draft sample"))
    else:
        after = typed(scenario, TYPE, "HeadingSample body")
        fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body",
                                                           has_lossy_value=True))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None
    assert scenario.watch.stable_regions == []


@pytest.mark.parametrize(("is_strict", "written", "runs"), [
    (True, "draft sample", False), (False, "draft sample", True), (False, "another draft", False)])
def test_enter_with_no_edit_before_it_runs_only_on_the_text_that_was_planned(
        is_strict: bool, written: str, runs: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    scenario = Scenario(element=editor(value="draft sample"))
    snapshot = scenario.snapshot()
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value=written))

    confirmed = confirm(scenario, ENTER, snapshot, fresh)

    assert (confirmed is fresh) is runs
    assert scenario.watch.stable_regions == []


def test_enter_rejects_a_failed_stable_region_double_check() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.watch.stable_result = False
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None


def test_enter_rejects_a_structural_change_after_after_step() -> None:
    scenario = Scenario()
    after = typed(scenario)
    scenario.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None


def test_enter_rejects_a_structural_change_during_the_fresh_read() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))
    scenario.watch.changed_regions.add(REGION)

    def read() -> Snapshot:
        scenario.streams.latest().emit("AXFocusedUIElementChanged", NotificationMetadata(window=WINDOW))

        return fresh

    confirmed = scenario.turn.confirmed(ENTER, after, None, read)

    assert confirmed is None


def test_enter_rejects_a_stop_during_the_fresh_read() -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="HeadingSample body"))
    scenario.watch.changed_regions.add(REGION)

    def read() -> Snapshot:
        scenario.stopped[0] = True

        return fresh

    confirmed = scenario.turn.confirmed(ENTER, after, None, read)

    assert confirmed is None


@pytest.mark.parametrize("action", [
    TYPE, FOCUS, Action("select_text", target=2, text="body"), Action("select_text", text="body"),
])
def test_a_caret_that_blinks_in_a_page_does_not_refuse_work_on_its_text(action: Action) -> None:
    scenario = Scenario(app=BROWSER, element=editor(in_web=True), binding=WEB_BINDING)
    scenario.watch.only_caret_result = True
    scenario.watch.changed_regions = {REGION}
    fresh = scenario.snapshot()

    assert confirm(scenario, action, scenario.before, fresh) is fresh


def test_a_page_that_draws_over_its_text_refuses_work_on_it() -> None:
    scenario = Scenario(app=BROWSER, element=editor(in_web=True), binding=WEB_BINDING)
    scenario.watch.changed_regions = {REGION}

    assert confirm(scenario, TYPE, scenario.before, scenario.snapshot()) is None
