from dataclasses import replace

from tests.actions.test_controlactions import element, snapshot

from runtime.actions import parse_line
from runtime.controlaction import typing_refusal
from runtime.progress.screen import Screen
from runtime.progress.tracker import Progress
from runtime.session import Report


def test_a_focused_unknown_control_cannot_override_live_read_only_state() -> None:
    focused = element(1, "Private", "AXSecureTextField", "securefield", secure=True, focused=True)

    assert typing_refusal(focused, {"AXReadOnly": True}, is_focused=True) is not None


def test_a_range_change_is_progress_even_when_the_slider_value_stays_fixed() -> None:
    slider = element(1, "Range", "AXSlider", "slider", value="2", value_range="0..5")
    before = Screen.read(snapshot(slider), None)
    after = Screen.read(snapshot(replace(slider, value_range="0..10")), None)

    assert before.change(after)


def test_menu_progress_does_not_trigger_an_unchanged_screen_loop() -> None:
    progress = Progress(Report("en", "toggle"), [], None)
    menu = element(1, "View > Sidebar", "AXMenuItem", "menu")
    action = parse_line("press #1")

    for marked in [False, True, False, True]:
        assert progress.observe(snapshot(replace(menu, marked=marked)))
        assert progress.can_run(action)
        progress.applied(action)
