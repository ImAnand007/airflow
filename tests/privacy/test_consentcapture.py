from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from PIL import Image

from runtime import look
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.picturebudget import PictureBudget, PictureContext
from runtime.picturescreen import Captured

FRAME = [0.0, 0.0, 8.0, 8.0]
REVOCATIONS = ("close", "disabled", "changed")


class Switches:
    def __init__(self) -> None:
        self.enabled = True
        self.changed = False

    def is_enabled(self) -> bool:
        return self.enabled

    def is_changed(self) -> bool:
        return self.changed


def revoke(switches: Switches, request: look.PictureRequest, kind: str) -> None:
    if kind == "close":
        request.close()
    elif kind == "disabled":
        switches.enabled = False
    else:
        switches.changed = True


def snapshot(elements: list[Element] | None = None) -> Snapshot:
    return Snapshot(
        app={"bundle_id": "org.example.board", "pid": 7},
        window="Board",
        binding=Binding("window"),
        elements=elements if elements is not None else [],
    )


class FakeScreen:
    def __init__(self, switches: Switches, current: Snapshot) -> None:
        self.switches = switches
        self.current = current
        self.takes = 0
        self.ocrs = 0
        self.take_hook: Callable[[], None] | None = None
        self.ocr_hook: Callable[[], None] | None = None

    def is_enabled(self) -> bool:
        return self.switches.is_enabled()

    def read(self) -> Snapshot:
        return self.current


class CaptureScreen(FakeScreen):
    def capture(self, context: PictureContext) -> Captured:
        self.takes += 1
        if self.take_hook is not None:
            self.take_hook()

        return Captured(Image.new("RGB", (8, 8), "white"), FRAME.copy(), object())

    def is_safe_text(self, captured: Captured) -> bool:
        self.ocrs += 1
        if self.ocr_hook is not None:
            self.ocr_hook()

        return True


class GrabScreen(FakeScreen):
    def grab(self, context: PictureContext) -> tuple[object, list[float]]:
        self.takes += 1
        if self.take_hook is not None:
            self.take_hook()

        return Image.new("RGB", (8, 8), "white"), FRAME.copy()


class Preparing:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, whole: object, window_frame: list[float], shown: Element,
                 started: float) -> look.Picture:
        self.calls += 1
        return look.Picture("data:image/jpeg;base64,prepared", shown.id, 8, 8, 0.0)


class RevokingBudget(PictureBudget):
    def __init__(self, on_count: Callable[[], None], limit: int | None = None) -> None:
        if limit is None:
            super().__init__()
        else:
            super().__init__(limit)

        self.on_count = on_count

    def count(self) -> bool:
        self.on_count()
        return super().count()


class RevokingElements(list[Element]):
    def __init__(self, on_iterate: Callable[[], None]) -> None:
        super().__init__()
        self.on_iterate = on_iterate
        self.armed = False
        self.triggered = False

    def __iter__(self) -> Iterator[Element]:
        if self.armed and not self.triggered:
            self.triggered = True
            self.on_iterate()

        return super().__iter__()


@pytest.mark.parametrize("screen_type", [CaptureScreen, GrabScreen])
@pytest.mark.parametrize("kind", REVOCATIONS)
def test_take_rechecks_consent_after_the_budget_reservation(
        screen_type: type[FakeScreen], kind: str) -> None:
    switches = Switches()
    current = snapshot()
    screen = screen_type(switches, current)
    requests: list[look.PictureRequest] = []

    def on_count() -> None:
        revoke(switches, requests[0], kind)

    budget = RevokingBudget(on_count)
    prepare = Preparing()
    request = look.PictureRequest(screen, budget, prepare)
    requests.append(request)

    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 0
    assert screen.ocrs == 0
    assert prepare.calls == 0
    assert budget.taken == 1
    assert current.elements == []


def test_a_revoked_reservation_keeps_the_budget_bounded_without_grabbing() -> None:
    switches = Switches()
    current = snapshot()
    screen = GrabScreen(switches, current)
    revoked = False

    def on_count() -> None:
        nonlocal revoked
        if not revoked:
            revoked = True
            switches.enabled = False

    budget = RevokingBudget(on_count, limit=1)
    request = look.PictureRequest(screen, budget, Preparing())

    assert request.take(current, switches.is_changed) is None
    switches.enabled = True
    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 0
    assert budget.taken == 1
    assert budget.remaining == 0


@pytest.mark.parametrize("screen_type", [CaptureScreen, GrabScreen])
@pytest.mark.parametrize("kind", REVOCATIONS)
def test_take_rechecks_consent_after_the_capture_starts(
        screen_type: type[FakeScreen], kind: str) -> None:
    switches = Switches()
    current = snapshot()
    screen = screen_type(switches, current)
    requests: list[look.PictureRequest] = []

    def during_take() -> None:
        revoke(switches, requests[0], kind)

    screen.take_hook = during_take
    prepare = Preparing()
    request = look.PictureRequest(screen, PictureBudget(), prepare)
    requests.append(request)

    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 1
    assert screen.ocrs == 0
    assert prepare.calls == 0
    assert current.elements == []


@pytest.mark.parametrize("kind", REVOCATIONS)
def test_take_rechecks_consent_before_ocr_after_the_capture_returns(kind: str) -> None:
    switches = Switches()
    requests: list[look.PictureRequest] = []
    elements = RevokingElements(lambda: revoke(switches, requests[0], kind))
    current = snapshot(elements)
    screen = CaptureScreen(switches, current)
    prepare = Preparing()

    def arm() -> None:
        elements.armed = True

    screen.take_hook = arm
    request = look.PictureRequest(screen, PictureBudget(), prepare)
    requests.append(request)

    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 1
    assert elements.triggered
    assert screen.ocrs == 0
    assert prepare.calls == 0
    assert current.elements == []


@pytest.mark.parametrize("kind", REVOCATIONS)
def test_take_rechecks_consent_after_ocr_and_preparation_before_handoff(kind: str) -> None:
    switches = Switches()
    current = snapshot()
    requests: list[look.PictureRequest] = []

    def during_ocr() -> None:
        revoke(switches, requests[0], kind)

    screen = CaptureScreen(switches, current)
    screen.ocr_hook = during_ocr
    prepare = Preparing()
    request = look.PictureRequest(screen, PictureBudget(), prepare)
    requests.append(request)

    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 1
    assert screen.ocrs == 1
    assert prepare.calls == 1
    assert current.elements == []


@pytest.mark.parametrize("kind", REVOCATIONS)
def test_take_rechecks_consent_after_rendering_before_handoff(kind: str) -> None:
    switches = Switches()
    requests: list[look.PictureRequest] = []
    elements = RevokingElements(lambda: revoke(switches, requests[0], kind))
    current = snapshot(elements)
    plain = snapshot(list(elements))
    screen = GrabScreen(switches, plain)

    def arm() -> None:
        elements.armed = True

    screen.take_hook = arm
    prepare = Preparing()
    request = look.PictureRequest(screen, PictureBudget(), prepare)
    requests.append(request)

    assert request.take(current, switches.is_changed) is None
    assert screen.takes == 1
    assert elements.triggered
    assert current.elements == []
