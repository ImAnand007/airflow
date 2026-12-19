from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from benchmark.vision_chain import BenchmarkSetup, main, run_benchmark
from benchmark.vision_scene import Scene, TruthLabel

FRAME = (-400.0, -300.0, 200.0, 200.0)
WIDTH = 200
HEIGHT = 200
SEND = TruthLabel("Send", (-360.0, -260.0, 60.0, 20.0))
BOX = [0.2, 0.2, 0.3, 0.1]


@dataclass(frozen=True)
class FakeImage:
    width: int
    height: int


class FakeGraphics:
    def __init__(self, delay_in_seconds: float = 0.0, events: list[str] | None = None) -> None:
        self.delay_in_seconds = delay_in_seconds
        self.events = events if events is not None else []
        self.scale_calls: list[tuple[object, int, int]] = []

    def image_size(self, image: object) -> tuple[int, int] | None:
        if isinstance(image, FakeImage):
            return image.width, image.height

        return None

    def scale_image(self, image: object, width: int, height: int) -> object | None:
        self.events.append("scale")
        self.scale_calls.append((image, width, height))
        if self.delay_in_seconds > 0:
            time.sleep(self.delay_in_seconds)

        return FakeImage(width, height)


class RecordingReader:
    def __init__(self, events: list[str] | None = None) -> None:
        self.events = events if events is not None else []
        self.calls: list[tuple[object, str]] = []

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8,
                 level: str = "ui") -> list[tuple[str, list[float]]]:
        self.events.append("read")
        self.calls.append((image, level))

        return [("Send", list(BOX))]


class DenyAllowed:
    def __call__(self) -> bool:
        return False


def fake_scene(scale: int) -> Scene:
    return Scene(name=f"{scale}x", scale=scale, image=FakeImage(WIDTH * scale, HEIGHT * scale), frame=FRAME,
                 image_width=WIDTH * scale, image_height=HEIGHT * scale, labels=(SEND,))


def test_default_benchmark_keeps_native_images_without_scaling() -> None:
    scenes = (fake_scene(1), fake_scene(2))
    graphics = FakeGraphics()
    reader = RecordingReader()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=scenes, read=reader, graphics=graphics)

    summary = run_benchmark(setup)

    assert summary.scale_1x is False
    assert graphics.scale_calls == []
    assert {id(image) for image, _ in reader.calls} == {id(scene.image) for scene in scenes}


def test_scale_1x_scales_one_x_grabs_with_production_scaler_before_ocr() -> None:
    one, two = fake_scene(1), fake_scene(2)
    events: list[str] = []
    graphics = FakeGraphics(events=events)
    reader = RecordingReader(events=events)
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(one, two), read=reader, scale_1x=True,
                           graphics=graphics)

    summary = run_benchmark(setup)

    assert summary.scale_1x is True
    assert graphics.scale_calls == [(one.image, WIDTH * 2, HEIGHT * 2)] * 6
    assert events[:2] == ["scale", "read"]
    images = [image for image, _ in reader.calls]
    assert [image for image in images if id(image) == id(two.image)] == [two.image] * 3
    assert [image for image in images if id(image) not in {id(one.image), id(two.image)}] == [
        FakeImage(WIDTH * 2, HEIGHT * 2)] * 6


def test_scale_1x_timings_include_scaling_before_reading() -> None:
    graphics = FakeGraphics(delay_in_seconds=0.02)
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(fake_scene(1),), read=RecordingReader(),
                           scale_1x=True, graphics=graphics)

    summary = run_benchmark(setup)

    for entry in summary.modes.values():
        assert entry.p50_ms >= 15.0
        assert entry.scenes["1x"].p50_ms >= 15.0


def test_scale_1x_preserves_privacy_probe_short_circuits() -> None:
    graphics = FakeGraphics()
    reader = RecordingReader()
    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(fake_scene(1),), read=reader, allowed=DenyAllowed(),
                           scale_1x=True, graphics=graphics)

    summary = run_benchmark(setup)

    assert len(graphics.scale_calls) == 3
    assert len(reader.calls) == 3
    for entry in summary.modes.values():
        assert (entry.privacy_checked, entry.privacy_suppressed) == (4, 4)


def test_injected_scaler_is_used_for_scale_1x() -> None:
    scene = fake_scene(1)
    calls: list[tuple[object, list[float]]] = []

    def scale(image: object, frame: list[float]) -> object:
        calls.append((image, list(frame)))
        return image

    setup = BenchmarkSetup(runs=1, warm_up_runs=0, scenes=(scene,), read=RecordingReader(), scale_1x=True,
                           scaler=scale)

    summary = run_benchmark(setup)

    assert summary.scale_1x is True
    assert calls and all(image is scene.image and frame == list(FRAME) for image, frame in calls)


def test_cli_scale_1x_flag_reports_mode_and_scales(capsys: pytest.CaptureFixture[str]) -> None:
    graphics = FakeGraphics()
    reader = RecordingReader()
    setup = BenchmarkSetup(runs=5, warm_up_runs=0, scenes=(fake_scene(1),), read=reader, graphics=graphics)

    status = main(["--runs", "1", "--scale-1x", "--json"], setup=setup)

    assert status == 0
    report = json.loads(capsys.readouterr().out)
    assert report["scale_1x"] is True
    assert report["measured_runs"] == 1
    assert graphics.scale_calls
