"""The sight-only path belongs to a window with nothing to name, not to every turn with a picture."""
from dataclasses import replace

import pytest

from runtime import look, preferences, surface
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import BRAIN, Step, config
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

SAID = "make it bigger"


def named_window() -> Snapshot:
    """A window whose controls all have names."""
    app = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3}
    controls = [Element(i, "AXButton", "button", f"Control {i}", frame=[10.0 * i, 10.0, 30.0, 30.0])
                for i in range(1, 12)]

    return Snapshot(app=app, window="Notes", binding=Binding("notes"), elements=controls)


def drawn_window() -> Snapshot:
    """A window that is one nameless picture inside."""
    app = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3}
    frame = [0.0, 0.0, 800.0, 600.0]
    canvas = Element(1, "AXImage", surface.SURFACE_KIND, surface.surface_label(frame), frame=frame, in_web=True)

    return Snapshot(app=app, window="Notes", binding=Binding("notes"), elements=[canvas])


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> LiveCommand:
    """A command whose cloud planner is given a picture on every turn."""
    monkeypatch.setenv("AIRFLOW_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    live = LiveCommand(FakeSession([]), FakeExecutor(), router=FakeRouter({}), log=lambda *_: None,
                       cloud=FakeSession([]))
    request.addfinalizer(live.close)

    return live


def test_a_named_window_is_not_worked_on_by_sight_although_a_picture_goes_with_every_turn(monkeypatch, request):
    live = command(monkeypatch, request)
    snapshot = named_window()

    assert look.always() is True and look.is_needed(snapshot) is False
    assert live._only_by_sight(Step(0, "other", BRAIN, None, SAID), snapshot) is False


def test_the_picture_taken_of_a_named_window_does_not_make_it_one_to_work_on_by_sight() -> None:
    snapshot = named_window()
    snapshot.elements.append(Element(12, look.WINDOW_ROLE, surface.SURFACE_KIND, "the whole window", seen=True))

    assert look.is_needed(snapshot) is False


def test_a_window_that_is_one_picture_is_worked_on_by_sight(monkeypatch, request):
    live = command(monkeypatch, request)
    snapshot = drawn_window()

    assert look.is_needed(snapshot) is True
    assert live._only_by_sight(Step(0, "other", BRAIN, None, SAID), snapshot) is True


def test_a_named_window_stays_off_the_sight_path_with_looking_on_but_not_every_turn(monkeypatch, request):
    live = command(monkeypatch, request)
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": False, "strict": False})

    assert live._only_by_sight(Step(0, "other", BRAIN, None, SAID), named_window()) is False


@pytest.mark.parametrize(("tools", "is_alone"), [(0, True), (4, True), (30, False)])
def test_a_drawing_with_a_bar_of_tools_around_it_is_worked_on_by_its_names_too(tools: int, is_alone: bool) -> None:
    window = drawn_window()
    bar = [Element(number, "AXButton", "button", f"Tool {number}", in_web=True) for number in range(2, tools + 2)]

    assert surface.is_alone(replace(window, elements=[*window.elements, *bar])) is is_alone
