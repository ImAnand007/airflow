from __future__ import annotations

import threading
import time
from collections.abc import Callable

import pytest

from runtime.host.capturelimit import GRAPHICS_OF_A_CAPTURE, CaptureLimit, GraphicsLoader, captures

SHORT = 0.05


def test_a_capture_in_time_gives_its_picture() -> None:
    assert CaptureLimit(SHORT * 100).take(lambda: "picture") == "picture"


def test_a_capture_the_system_holds_gives_nothing_and_does_not_hold_who_asked() -> None:
    let_go = threading.Event()
    limit = CaptureLimit(SHORT)
    began = time.monotonic()

    assert limit.take(let_go.wait) is None
    assert limit.take(lambda: "picture") is None
    assert time.monotonic() - began < SHORT * 20

    let_go.set()


def test_pictures_come_again_once_the_held_capture_ended() -> None:
    let_go = threading.Event()
    limit = CaptureLimit(SHORT)
    limit.take(let_go.wait)

    let_go.set()
    deadline = time.monotonic() + SHORT * 100
    while (picture := limit.take(lambda: "picture")) is None and time.monotonic() < deadline:
        time.sleep(SHORT / 10)

    assert picture == "picture"


def at_once(limit: CaptureLimit, *captures_asked: Callable[[], object]) -> None:
    asking = [threading.Thread(target=limit.take, args=(capture,)) for capture in captures_asked]
    for thread in asking:
        thread.start()
    for thread in asking:
        thread.join()


def test_two_captures_held_at_the_same_time_are_both_waited_for_and_their_threads_used_again() -> None:
    let_go = [threading.Event(), threading.Event()]
    limit, meeting, served = CaptureLimit(SHORT * 4), threading.Barrier(2), []

    def held(until: threading.Event) -> None:
        served.append(threading.get_ident())
        until.wait()

    def meets() -> None:
        served.append(threading.get_ident())
        meeting.wait(SHORT * 100)

    at_once(limit, lambda: held(let_go[0]), lambda: held(let_go[1]))
    let_go[1].set()
    time.sleep(SHORT)
    assert limit.take(lambda: "picture") is None

    let_go[0].set()
    time.sleep(SHORT)
    at_once(limit, meets, meets)

    assert set(served[2:]) == set(served[:2])


def test_what_goes_wrong_in_a_capture_is_told_to_who_asked() -> None:
    def broken() -> object:
        raise OSError("no window")

    with pytest.raises(OSError, match="no window"):
        CaptureLimit().take(broken)


def test_what_the_system_makes_on_its_way_to_a_picture_is_let_go_with_it() -> None:
    objc = pytest.importorskip("objc")
    foundation = pytest.importorskip("Foundation")
    made = []

    def capture() -> str:
        made.append(objc.WeakRef(foundation.NSMutableData.dataWithLength_(1000)))
        return "picture"

    assert [captures.take(capture) for _ in range(3)] == ["picture"] * 3
    assert [each() for each in made] == [None] * 3


class LazyGraphics:
    """A module that finds a name the first time it is asked, and breaks when two threads ask at once."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self._asking = threading.Lock()

    def __getattr__(self, name: str) -> object:
        if not self._asking.acquire(blocking=False):
            raise KeyError(name)
        try:
            self.asked.append(name)
            time.sleep(0.002)
            return name
        finally:
            self._asking.release()


def test_the_names_of_a_capture_are_found_once_when_two_threads_look_at_the_same_time() -> None:
    graphics, loader = LazyGraphics(), GraphicsLoader()
    threads = [threading.Thread(target=loader.ready, args=(graphics,)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert graphics.asked == list(GRAPHICS_OF_A_CAPTURE)
