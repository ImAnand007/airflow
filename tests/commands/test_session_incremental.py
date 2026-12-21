from __future__ import annotations

from collections.abc import Callable, Iterator
from types import SimpleNamespace

import pytest
from PIL import Image


from runtime import host
from runtime.actions import Action, parse
from runtime.binding import Binding
from runtime.errors import BrainError
from runtime.executor import DONE, Result
from runtime.host.levels import UI_LEVEL, Label
from runtime.incremental.adapter import NativeOcrCache, NativeOcrTools
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import Report
from runtime.snapshot import Snapshot
from tests.support.vision_capture import PictureReader, WindowPixels

APP = {"pid": 7, "bundle_id": "org.example.board", "name": "Board"}
PRIVATE_APP = {"pid": 7, "bundle_id": "com.apple.mail", "name": "Mail"}
FRAME = [0.0, 0.0, 200.0, 100.0]
BOX = [0.1, 0.1, 0.4, 0.05]
NUMBER = 42


def binding(window: str = "window-a", page: str = "page-a", url: str = "https://board.example.org/one") -> Binding:
    return Binding(window, (0,), page, url)


def snapshot(app: dict | None = None, screen_binding: Binding | None = None) -> Snapshot:
    return Snapshot(app=dict(APP if app is None else app), window="Board",
                    binding=screen_binding or binding(), elements=[])


def picture() -> Image.Image:
    return Image.new("RGB", (200, 100), (10, 20, 30))


class Graphics:
    def __init__(self) -> None:
        self.crops: list[tuple[int, int, int, int]] = []

    def size(self, image: object) -> tuple[int, int] | None:
        return image.size if isinstance(image, Image.Image) else None

    def to_picture(self, image: object) -> Image.Image | None:
        return image if isinstance(image, Image.Image) else None

    def crop(self, image: object, box: tuple[int, int, int, int]) -> object | None:
        self.crops.append(box)
        return image.crop(box) if isinstance(image, Image.Image) else None


class NativeReader:
    def __init__(self, *results: list[Label]) -> None:
        self.results = list(results)
        self.handles: list[Image.Image] = []

    def __call__(self, image: object, languages: object = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
        assert isinstance(image, Image.Image)
        self.handles.append(image)
        return self.results.pop(0) if self.results else []


class Reader(PictureReader):
    def __init__(self, screen: Snapshot) -> None:
        super().__init__(screen)
        self.number = NUMBER

    def update(self, screen: Snapshot, number: int = NUMBER) -> None:
        self.snapshot, self.binding, self.number = screen, screen.binding, number

    def window_id(self, window: object) -> int | None:
        return self.number if window == self.binding.window else None

    def attr(self, handle: object, name: str) -> object:
        if handle == self.binding.window and name == "AXWindowNumber":
            return self.number
        return super().attr(handle, name)


class Pixels(WindowPixels):
    def __init__(self, image: object, number: int = NUMBER) -> None:
        super().__init__(APP["pid"], image, FRAME.copy())
        self.number = number
        self.is_available = True

    def available(self) -> bool:
        return self.is_available

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        return (self.number, self.frame.copy()) if pid == self.pid else None

    def grab_window(self, window_number: int) -> object:
        assert window_number == self.number
        self.grabs += 1
        return self.image

    def update(self, image: object, number: int = NUMBER) -> None:
        self.image, self.number = image, number


class Brain:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str], on_plan: Callable[[int], None] | None = None) -> None:
        self.replies = list(replies)
        self.on_plan = on_plan
        self.calls: list[Snapshot] = []
        self.last = Call()
        self.error: Exception | None = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        if self.error is not None:
            raise self.error
        self.calls.append(snap)
        if self.on_plan is not None:
            self.on_plan(len(self.calls))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Executor:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line())


class IncrementalSession(Session):
    def __init__(self, brain: Brain, executor: Executor, reader: Reader,
                 factory: Callable[[], NativeOcrCache]) -> None:
        super().__init__(brain, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self.factory = factory
        self.screen_available = lambda: True

    def _ocr_cache(self) -> NativeOcrCache:
        return self.factory()

    def _write(self, rep: Report) -> None:
        pass


def make_cache(graphics: Graphics, native: NativeReader) -> NativeOcrCache:
    return NativeOcrCache(NativeOcrTools(graphics=graphics, read=native))


@pytest.fixture(autouse=True)
def reset_host() -> Iterator[None]:
    yield
    host.set_host(None)


def test_unchanged_turns_share_one_task_cache_and_capture_once_per_turn() -> None:
    graphics, native = Graphics(), NativeReader([("Draw", BOX)])
    created: list[NativeOcrCache] = []

    def factory() -> NativeOcrCache:
        cache = make_cache(graphics, native)
        created.append(cache)
        return cache

    reader, pixels = Reader(snapshot()), Pixels(picture())
    host.set_host(SimpleNamespace(pixels=pixels))
    brain = Brain(['answer "one"', "done"])

    IncrementalSession(brain, Executor(), reader, factory).handle("describe the board", "en")

    assert len(created) == 1 and len(native.handles) == 1
    assert pixels.grabs == 2 and graphics.crops == []
    assert [element.label for element in brain.calls[0].elements] == ["Draw"]
    assert [element.label for element in brain.calls[1].elements] == ["Draw"]


@pytest.mark.parametrize("change", ["window", "document"])
def test_changed_window_or_document_reads_fresh_without_mixing_labels(change: str) -> None:
    graphics, native = Graphics(), NativeReader([("First", BOX)], [("Second", BOX)])
    cache = make_cache(graphics, native)
    reader, pixels = Reader(snapshot()), Pixels(picture())
    host.set_host(SimpleNamespace(pixels=pixels))
    brain = Brain(['answer "one"', "done"])

    def advance(count: int) -> None:
        if count != 1:
            return
        if change == "window":
            second = snapshot(screen_binding=binding("window-b", "page-b", "https://board.example.org/two"))
            reader.update(second, NUMBER + 1)
            pixels.update(picture(), NUMBER + 1)
        else:
            second = snapshot(screen_binding=binding("window-a", "page-a", "https://board.example.org/two"))
            reader.update(second)

    brain.on_plan = advance
    IncrementalSession(brain, Executor(), reader, lambda: cache).handle("describe the board", "en")

    assert len(native.handles) == 2
    assert [element.label for element in brain.calls[0].elements] == ["First"]
    assert [element.label for element in brain.calls[1].elements] == ["Second"]


@pytest.mark.parametrize("case", ["private", "invalid", "disabled", "skipped"])
def test_ineligible_turn_clears_cache_without_capture(case: str) -> None:
    graphics, native = Graphics(), NativeReader([("First", BOX)], [("Second", BOX)])
    cache = make_cache(graphics, native)
    reader, pixels = Reader(snapshot()), Pixels(picture())
    host.set_host(SimpleNamespace(pixels=pixels))
    brain = Brain(['answer "one"', 'answer "two"', "done"])
    session = IncrementalSession(brain, Executor(), reader, lambda: cache)

    def issue() -> None:
        if case == "private":
            reader.update(snapshot(app=PRIVATE_APP))
        elif case == "invalid":
            reader.update(snapshot(app={"name": "Board"}))
        elif case == "disabled":
            session.screen_available = lambda: False
        else:
            pixels.is_available = False

    def restore() -> None:
        reader.update(snapshot())
        session.screen_available = lambda: True
        pixels.is_available = True

    def advance(count: int) -> None:
        if count == 1:
            issue()
        elif count == 2:
            restore()

    brain.on_plan = advance
    session.handle("describe the board", "en")

    assert len(native.handles) == 2 and pixels.grabs == 2
    assert brain.calls[1].elements == []
    assert [element.label for element in brain.calls[2].elements] == ["Second"]


@pytest.mark.parametrize("exit_kind", ["finished", "brain_error"])
def test_task_cache_is_cleared_on_every_exit(exit_kind: str) -> None:
    graphics, native = Graphics(), NativeReader([("First", BOX)], [("Second", BOX)])
    cache = make_cache(graphics, native)
    reader, pixels = Reader(snapshot()), Pixels(picture())
    host.set_host(SimpleNamespace(pixels=pixels))
    first = Brain([] if exit_kind == "brain_error" else ["done"])
    if exit_kind == "brain_error":
        first.error = BrainError("planner down")

    IncrementalSession(first, Executor(), reader, lambda: cache).handle("describe the board", "en")

    assert len(native.handles) == 1
    IncrementalSession(Brain(["done"]), Executor(), reader, lambda: cache).handle("describe the board", "en")
    assert len(native.handles) == 2 and pixels.grabs == 2


def test_sensitive_reading_is_not_cached() -> None:
    graphics, native = Graphics(), NativeReader([("Enter your password", BOX)], [("Safe", BOX)])
    cache = make_cache(graphics, native)
    reader, pixels = Reader(snapshot()), Pixels(picture())
    host.set_host(SimpleNamespace(pixels=pixels))
    brain = Brain(['answer "one"', "done"])

    IncrementalSession(brain, Executor(), reader, lambda: cache).handle("describe the board", "en")

    assert len(native.handles) == 2 and pixels.grabs == 2
    assert brain.calls[0].elements == []
    assert [element.label for element in brain.calls[1].elements] == ["Safe"]
    assert "password" not in brain.calls[0].serialize(private=False).lower()
