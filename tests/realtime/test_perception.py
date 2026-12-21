from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest
from PIL import Image

from runtime import preferences
from runtime.actions import Action
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import PictureContext, capture_context
from runtime.picturescreen import Captured
from runtime.realtime.perception import LiveObservation
from runtime.snapshot import Element, Snapshot

FRAME = [0.0, 0.0, 60.0, 60.0]
BINDING = Binding("window", (), "page", "https://board.example.org/")
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
INSIDE = (40, 40, 50, 50)
OUTSIDE = (2, 2, 8, 8)


class FakeScreen:
    def __init__(self) -> None:
        self.image = Image.new("RGB", (60, 60), WHITE)
        self.enabled = True
        self.allowed = True
        self.number = 7
        self.captures = 0

    def is_enabled(self) -> bool:
        return self.enabled

    def capture(self, context: PictureContext) -> Captured | None:
        self.captures += 1
        if not self.enabled or not self.allowed:
            return None

        return Captured(self.image.copy(), FRAME.copy(), self, self.number)

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        return image

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        return image

    def paint(self, box: tuple[int, int, int, int], color: tuple[int, int, int]) -> None:
        self.image.paste(color, box)


def snapshot(elements: list[Element] | None = None, binding: Binding = BINDING,
             pid: int = 7) -> Snapshot:
    app = {"name": "Fake", "pid": pid, "bundle_id": "org.example.board"}
    return Snapshot(app=app, window="Board", binding=binding,
                    elements=list(elements if elements is not None else [element()]))


def element(identifier: int = 1, handle: str = "go", label: str = "Go") -> Element:
    return Element(id=identifier, role="AXButton", kind="button", label=label,
                   frame=[40.0, 40.0, 10.0, 10.0], handle=handle)


def context(shape: Snapshot | None = None) -> PictureContext:
    found = capture_context(shape if shape is not None else snapshot())
    assert found is not None
    return found


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    preferences.reset()
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    yield
    preferences.reset()


@pytest.fixture
def make_observation() -> Iterator[Callable[[FakeScreen, Callable[[], bool]], LiveObservation]]:
    created: list[LiveObservation] = []

    def make(screen: FakeScreen, stopped: Callable[[], bool] = lambda: False) -> LiveObservation:
        observation = LiveObservation(screen, stopped)
        created.append(observation)
        return observation

    yield make
    for observation in created:
        observation.clear()


def press() -> Action:
    return Action("press", target=1)


def test_bound_watch_refuses_a_change_inside_the_target_region(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.paint(INSIDE, BLACK)

    assert not observation.is_current(press(), snapshot())


def test_bound_watch_allows_an_unrelated_change_outside_the_region(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.paint(OUTSIDE, BLACK)

    assert observation.is_current(press(), snapshot())
    assert observation.has_changed()


def test_a_lost_bound_watch_refuses_even_after_pixels_return(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.allowed = False
    assert not observation.is_current(press(), snapshot())
    assert observation.has_changed()

    screen.allowed = True

    assert not observation.is_current(press(), snapshot())


def test_bound_capture_never_replaces_its_watch_even_when_healthy(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.paint(INSIDE, BLACK)
    observation.on_capture(context(), screen.capture(context()))

    assert not observation.is_current(press(), snapshot())


def test_bound_capture_never_renews_its_watch_after_it_is_lost(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.allowed = False
    assert not observation.is_current(press(), snapshot())
    screen.allowed = True
    observation.on_capture(context(), screen.capture(context()))

    assert not observation.is_current(press(), snapshot())


def test_capture_without_a_bound_resolution_starts_a_visual_watch(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    first = context()
    observation.on_capture(first, screen.capture(first))

    assert observation.is_current(press(), snapshot())

    screen.paint(INSIDE, BLACK)

    assert not observation.is_current(press(), snapshot())


def test_capture_without_a_resolution_refreshes_an_unbound_baseline(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    first = context()
    observation.on_capture(first, screen.capture(first))
    screen.paint(INSIDE, BLACK)
    observation.on_capture(first, screen.capture(first))

    assert observation.is_current(press(), snapshot())


def test_capture_without_a_resolution_rejects_a_crossed_document(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    first = context()
    observation.on_capture(first, screen.capture(first))
    crossed = snapshot(binding=Binding("other-window", (), "page", "https://board.example.org/"))

    assert not observation.is_current(press(), crossed)


def test_clear_closes_the_watch_and_refuses_the_old_baseline(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())

    observation.clear()

    assert not observation.has_changed()
    assert observation.is_current(Action("key", text="cmd+l"), snapshot())
    assert not observation.is_current(press(), snapshot())


def test_a_reused_id_with_a_new_handle_is_refused(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot([element(handle="old")]))

    assert not observation.is_current(press(), snapshot([element(handle="new")]))


def test_a_missing_fresh_target_is_refused(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot([element()]))

    assert not observation.is_current(press(), snapshot([element(2, "other", "Other")]))


def test_look_disabled_keeps_ax_only_use_with_fresh_target_verification(make_observation) -> None:
    screen = FakeScreen()
    screen.enabled = False
    observation = make_observation(screen)
    observation.bind(snapshot())

    assert observation.is_current(press(), snapshot())
    assert not observation.is_current(press(), snapshot([element(handle="other")]))
    assert not observation.has_changed()
    assert screen.captures == 0


def test_missing_capture_permission_keeps_ax_only_use(make_observation) -> None:
    screen = FakeScreen()
    screen.allowed = False
    observation = make_observation(screen)
    observation.bind(snapshot())

    assert observation.is_current(press(), snapshot())
    assert not observation.has_changed()
    assert screen.captures == 1


def test_consent_revocation_loses_the_bound_watch_for_good(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    observation.bind(snapshot())
    screen.enabled = False
    assert not observation.is_current(press(), snapshot())

    screen.enabled = True

    assert not observation.is_current(press(), snapshot())


def test_stop_invalidates_the_observation_and_blocks_capture(make_observation) -> None:
    screen = FakeScreen()
    stopped = [False]
    observation = make_observation(screen, lambda: stopped[0])
    observation.bind(snapshot())
    stopped[0] = True

    assert not observation.is_current(press(), snapshot())
    assert observation.has_changed()

    other = FakeScreen()
    stopped_before = make_observation(other, lambda: True)
    stopped_before.bind(snapshot())
    assert other.captures == 0

    def raising() -> bool:
        raise RuntimeError("stop")

    assert not make_observation(FakeScreen(), raising).is_current(press(), snapshot())


def test_independent_actions_are_left_to_the_executor(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)

    assert observation.is_current(Action("open_app", text="Notes"), snapshot())


def test_malformed_target_without_a_bound_resolution_is_refused(make_observation) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    first = context()
    observation.on_capture(first, screen.capture(first))

    assert not observation.is_current(Action("press", target=9), snapshot())


@pytest.mark.parametrize("changed", [replace(snapshot(), window="Other"), replace(snapshot(), dialog="sheet")])
def test_unbound_capture_rejects_changed_window_or_sheet(make_observation, changed: Snapshot) -> None:
    screen = FakeScreen()
    observation = make_observation(screen)
    first = context()
    observation.on_capture(first, screen.capture(first))

    assert not observation.is_current(press(), changed)


def test_targetless_ax_only_commands_run_before_first_frame(make_observation) -> None:
    observation = make_observation(FakeScreen())

    assert observation.is_current(Action("key", text="cmd+l"), snapshot())
    assert observation.is_current(Action("scroll", text="down"), snapshot())
