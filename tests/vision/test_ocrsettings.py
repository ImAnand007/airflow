from __future__ import annotations

from runtime.host.levels import UI_LEVEL
from runtime.incremental.adapter import NativeOcrCache, NativeOcrTools
from runtime.localcapture import LocalCapture
from tests.support.vision_capture import WINDOW_NUMBER
from tests.vision.test_ocrbridge import (APP, BOX, FRAME, FakeGraphics, NativeReader, WindowPixels,
                                          native, picture, snapshot)


def test_huge_min_confidence_in_configuration_falls_back_to_the_default_settings() -> None:
    image = native(picture())
    pixels = WindowPixels(APP["pid"], image, FRAME.copy())
    native_reader = NativeReader([("Draw", BOX)])
    cache = NativeOcrCache(NativeOcrTools(graphics=FakeGraphics(), read=native_reader))
    captured = LocalCapture(image=image, frame=FRAME.copy(), number=WINDOW_NUMBER,
                             pixels=pixels, pid=APP["pid"], bundle_id=APP["bundle_id"])

    found = cache.read(snapshot(), captured, {"languages": ["en-US"], "min_confidence": 10**400})

    assert found == [("Draw", BOX)]
    assert native_reader.calls == [(None, 0.4, 1, UI_LEVEL)]
