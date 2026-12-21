import base64
import threading
from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from PIL import Image

from runtime import host, preferences, surface
from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.fast import config
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.tools import build_tools
from runtime.result import Result
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels

FRAME = [0.0, 0.0, 1512.0, 982.0]
APP = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 42}


class LimitedPixels(WindowPixels):
    def __init__(self, valid_calls: int = 99) -> None:
        super().__init__(APP["pid"], Image.new("RGB", (1600, 1200), "white"), [0.0, 0.0, 800.0, 600.0])
        self.valid_calls = valid_calls
        self.window_of_calls = 0

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        self.window_of_calls += 1
        if self.window_of_calls > self.valid_calls:
            return None
        return super().window_of(pid)


class SilentExecutor:
    def __init__(self) -> None:
        self.stop = threading.Event()
        self.dry_run = False
        self.ran: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, language: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        return Result("done", action.line(), detail="ok")


class SilentService:
    def __init__(self, reader: PictureReader) -> None:
        executor = SilentExecutor()
        self.live = SimpleNamespace(session=SimpleNamespace(reader=reader), ex=executor)
        self.dry_run = False
        self.default_lang = "en"
        self.executor = executor

    def build(self) -> None:
        pass


@pytest.fixture(autouse=True)
def clean_looking(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    preferences.reset()
    host.set_host(None)
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    yield
    host.set_host(None)
    preferences.reset()


def board_snapshot() -> Snapshot:
    canvas = Element(1, "AXImage", "canvas", surface.surface_label(FRAME), frame=FRAME, handle="c", in_web=True)
    button = Element(2, "AXButton", "button", "Go", frame=[10.0, 10.0, 80.0, 22.0], handle="b")
    return Snapshot(app=dict(APP), window="Board", binding=BOARD, elements=[canvas, button])


def make_facade(pixels: LimitedPixels) -> tuple[ServiceFacade, SilentExecutor]:
    host.set_host(SimpleNamespace(pixels=pixels))
    reader = PictureReader(board_snapshot())
    service = SilentService(reader)
    return ServiceFacade(service, mode="act"), service.executor


def call_tool(facade: ServiceFacade, is_act: bool) -> dict:
    if is_act:
        facade.observe(False)
        return build_tools(facade).call({
            "name": "freefall_act",
            "arguments": {"lines": ["press #2"], "observe_after": True, "include_picture": True},
        })
    return build_tools(facade).call({"name": "freefall_observe", "arguments": {"include_picture": True}})


def images_in(result: dict) -> list[dict]:
    return [block for block in result["content"] if block["type"] == "image"]


@pytest.mark.parametrize("is_act", [False, True])
def test_a_verified_picture_is_released_through_both_tools(is_act: bool) -> None:
    pixels = LimitedPixels()
    facade, executor = make_facade(pixels)

    result = call_tool(facade, is_act)

    images = images_in(result)
    assert len(images) == 1
    assert base64.b64decode(images[0]["data"]).startswith(b"\xff\xd8")
    assert pixels.grabs == 1
    assert executor.ran == (["press #2"] if is_act else [])


@pytest.mark.parametrize("is_act", [False, True])
def test_without_consent_both_tools_return_no_picture_and_touch_no_pixels(monkeypatch: pytest.MonkeyPatch,
                                                                         is_act: bool) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    pixels = LimitedPixels()
    facade, _ = make_facade(pixels)

    result = call_tool(facade, is_act)

    assert images_in(result) == []
    assert pixels.grabs == 0
    assert pixels.window_of_calls == 0


@pytest.mark.parametrize("is_act", [False, True])
def test_a_changed_identity_before_release_withholds_the_picture_for_both_tools(is_act: bool) -> None:
    pixels = LimitedPixels(valid_calls=4)
    facade, _ = make_facade(pixels)

    result = call_tool(facade, is_act)

    assert images_in(result) == []
    assert pixels.grabs == 1
    assert pixels.window_of_calls >= 5
