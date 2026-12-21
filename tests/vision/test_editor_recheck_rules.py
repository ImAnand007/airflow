from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from tests.vision.test_editor_recheck_turn import (
    APP,
    ENTER,
    FOCUS,
    REGION,
    SELECT_ALL,
    TYPE,
    Scenario,
    confirm,
    editor,
    typed,
)

MESSAGING = {"name": "Messages", "bundle_id": "com.apple.MobileSMS", "pid": 3}


def test_enter_rejects_a_changed_risk_after_the_edit_readback() -> None:
    scenario = Scenario(app=MESSAGING)
    after = typed(scenario, value="draft sample")
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"),
                              app={**MESSAGING, "name": "Other"})

    confirmed = confirm(scenario, ENTER, after, fresh)

    assert confirmed is None


@pytest.mark.parametrize("action", [ENTER, SELECT_ALL, FOCUS])
@pytest.mark.parametrize("change", [
    "value", "handle", "frame", "focus", "window", "document", "pid", "app", "web", "secure",
])
def test_follow_ups_reject_a_fresh_read_that_changes_the_editor_or_identity(action: Action, change: str) -> None:
    scenario = Scenario()
    after = typed(scenario)
    changed = replace(scenario.editor, value="draft sample")
    app = None
    overrides: dict[str, object] = {}
    if change == "value":
        changed.value = "draft changed"
    if change == "handle":
        changed.handle = "other"
    if change == "frame":
        changed.frame = [12.0, 10.0, 20.0, 10.0]
    if change == "focus":
        changed.focused = False
    if change == "window":
        overrides["window"] = "Other"
    if change == "document":
        overrides["binding"] = Binding("other")
    if change == "pid":
        app = {**APP, "pid": 9}
    if change == "app":
        app = {**APP, "bundle_id": "org.example.other"}
    if change == "web":
        changed.in_web = True
    if change == "secure":
        changed.secure = True
    fresh = scenario.snapshot(editor_element=changed, app=app, **overrides)

    assert confirm(scenario, action, after, fresh) is None


@pytest.mark.parametrize("action", [ENTER, SELECT_ALL, FOCUS])
@pytest.mark.parametrize("change", ["dialog", "menu", "scope", "truncated"])
def test_follow_ups_reject_a_fresh_modal_or_truncated_editor(action: Action, change: str) -> None:
    scenario = Scenario()
    after = typed(scenario)
    overrides: dict[str, object] = {}
    changed = replace(scenario.editor, value="draft sample")
    if change == "dialog":
        overrides["dialog"] = "sheet"
    if change == "menu":
        overrides["context_menu"] = True
    if change == "scope":
        overrides["scope"] = "sheet"
    if change == "truncated":
        changed.value = "x" * 80
    fresh = scenario.snapshot(editor_element=changed, **overrides)

    assert confirm(scenario, action, after, fresh) is None


@pytest.mark.parametrize("attribute", [
    {"kind": "textfield", "role": "AXTextField"},
    {"secure": True},
    {"handle": None},
    {"frame": None},
    {"frame": [10.0, 10.0, 0.0, 10.0]},
    {"offscreen": True},
    {"value": "x" * 80},
])
@pytest.mark.parametrize("action", [ENTER, SELECT_ALL, FOCUS])
def test_follow_ups_only_allow_a_readable_native_textarea(attribute: dict, action: Action) -> None:
    element = editor(**attribute)
    scenario = Scenario(element=element)
    snapshot = scenario.snapshot(element)
    fresh = scenario.snapshot(element)
    if scenario.factory.watches:
        scenario.watch.changed_regions.add(REGION)
    scenario.turn.after_step(TYPE, snapshot, fresh)

    assert scenario.turn.confirmed(action, fresh, None, lambda: fresh) is None
    if scenario.factory.watches:
        assert scenario.watch.stable_regions == []


@pytest.mark.parametrize("action", [
    Action("key", text="cmd+enter"),
    Action("key", text="shift+enter"),
    Action("key", text="cmd+a"),
    Action("key", text="delete"),
    Action("focus", target=1),
    Action("select_text", target=2, text="draft"),
])
def test_other_keys_and_targets_never_use_the_native_editor_recheck(action: Action) -> None:
    scenario = Scenario()
    after = typed(scenario)
    fresh = scenario.snapshot(editor_element=replace(scenario.editor, value="draft sample"))
    scenario.watch.changed_regions.update({REGION, (0.0, 0.0, 5.0, 5.0)})

    assert confirm(scenario, action, after, fresh) is None
    assert scenario.watch.stable_regions == []
