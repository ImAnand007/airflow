from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from benchmark import retina
from benchmark.regions.fixtures import Change, band_for, change_for, render_change_picture
from benchmark.regions.geometry import (
    CENTER_TOLERANCE_IN_POINTS,
    Band,
    BoxedLabel,
    Label,
    Offset,
    merge_labels,
    translate_labels,
)
from benchmark.regions.report import summarize_scale
from benchmark.regions.schema import (
    FrameReading,
    MeasuredRun,
    Reader,
    RegionReading,
    RunSetup,
    ScaleSummary,
    TrialSetup,
    TrialSummary,
)
from benchmark.vision_scene import SCALES, Scene, build_scene
from runtime.host import recognition
from runtime.host.ocr_scale import scale_for_text

if TYPE_CHECKING:
    from PIL import Image

LANGUAGES = ["es-ES", "en-US"]
MIN_CONFIDENCE = 0.4
MAX_WORDS_PER_LINE = 1


def read_scaled_text(image: object, frame: Sequence[float]) -> list[Label]:
    """Scale a synthetic image as in production and read labels with UI recognition defaults."""
    scaled = scale_for_text(image, list(frame))
    return recognition.read_text(
        scaled,
        languages=LANGUAGES,
        min_confidence=MIN_CONFIDENCE,
        max_words_per_line=MAX_WORDS_PER_LINE,
    )


def run_trial(setup: TrialSetup | None = None) -> TrialSummary:
    """Measure whole and incremental OCR parity and timings on synthetic frames."""
    active_setup = TrialSetup() if setup is None else setup
    if active_setup.runs < 1:
        raise ValueError("runs must be at least one")
    if active_setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")

    scales = {f"{scale}x": measure_scale(scale, active_setup) for scale in SCALES}

    return TrialSummary(
        measured_runs=active_setup.runs,
        warm_up_runs=active_setup.warm_up_runs,
        center_tolerance_points=CENTER_TOLERANCE_IN_POINTS,
        scales=scales,
    )


def measure_scale(scale: int, setup: TrialSetup) -> ScaleSummary:
    """Measure one scale with a single retained previous full OCR for its background."""
    reader = read_scaled_text if setup.reader is None else setup.reader
    scene = build_scene(scale)
    base_two_x = retina.render_window()
    warm_up_setup = RunSetup(scene=scene, base_two_x=base_two_x, previous=(), reader=reader)

    for index in range(setup.warm_up_runs):
        _measure_run(warm_up_setup, change_for(scene, index), index % 2 == 0)

    previous = _read_previous(scene, reader)
    run_setup = replace(warm_up_setup, previous=previous)
    runs = [
        _measure_run(run_setup, change_for(scene, index), index % 2 == 0)
        for index in range(setup.runs)
    ]

    return summarize_scale(scene, runs)


def _read_previous(scene: Scene, reader: Reader) -> list[BoxedLabel]:
    import objc

    with objc.autorelease_pool():
        raw = reader(scene.image, scene.frame)
        offset: Offset = (0.0, 0.0, float(scene.image_width), float(scene.image_height), scene.scale)
        return translate_labels(raw, scene, offset)


def _measure_run(run_setup: RunSetup, change: Change, is_whole_first: bool) -> MeasuredRun:
    import objc

    with objc.autorelease_pool():
        scene = run_setup.scene
        picture = render_change_picture(run_setup.base_two_x, scene.scale, change)
        backing = retina._memory_image(picture)
        whole_image = backing[1]
        band = band_for(scene, change)
        if is_whole_first:
            whole = measure_whole(whole_image, scene, run_setup.reader)
            incremental = measure_incremental(picture, band, run_setup.previous, scene, run_setup.reader)
        else:
            incremental = measure_incremental(picture, band, run_setup.previous, scene, run_setup.reader)
            whole = measure_whole(whole_image, scene, run_setup.reader)
        return MeasuredRun(change=change, whole=whole, incremental=incremental)


def measure_whole(image: object, scene: Scene, reader: Reader) -> FrameReading:
    """Read and translate the whole synthetic frame through one OCR call, timing both."""
    started = time.perf_counter()
    raw = reader(image, scene.frame)
    offset: Offset = (0.0, 0.0, float(scene.image_width), float(scene.image_height), scene.scale)
    labels = translate_labels(raw, scene, offset)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return FrameReading(labels=labels, elapsed_ms=elapsed_ms)


def measure_incremental(
    picture: Image.Image,
    band: Band,
    previous: Sequence[BoxedLabel],
    scene: Scene,
    reader: Reader,
) -> RegionReading:
    """Crop, convert, read, translate and merge one padded band, timing all of it."""
    started = time.perf_counter()
    crop = picture.crop(band.pixels)
    backing = retina._memory_image(crop)
    raw = reader(backing[1], band.point_frame())
    region = translate_labels(raw, scene, band.crop_offset())
    merged = merge_labels(previous, region, band)
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return RegionReading(labels=merged, region_label_count=len(raw), elapsed_ms=elapsed_ms)
