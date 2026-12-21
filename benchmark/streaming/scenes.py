from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageDraw

from benchmark.streaming.schema import Sample, Scene, TargetBox

IMAGE_WIDTH = 64
IMAGE_HEIGHT = 48
FRAME_INTERVAL_IN_MS = 100
SCENE_DURATION_IN_MS = 3000
FRAME_COUNT = SCENE_DURATION_IN_MS // FRAME_INTERVAL_IN_MS
TARGET_TOP_MARGIN = 10
SCENE_NAMES = (
    "transient-popup",
    "sustained-popup",
    "target-vanishing",
    "delayed-enable",
    "unrelated-animation",
    "unchanged",
)
Color = tuple[int, int, int]
TargetState = Literal["enabled", "disabled", "absent"]


@dataclass(frozen=True)
class _Style:
    background: Color
    ink: Color
    enabled: Color
    enabled_mark: Color
    disabled: Color
    disabled_mark: Color
    popup: Color
    popup_mark: Color
    motion: Color
    motion_mark: Color


@dataclass(frozen=True)
class _Layout:
    target: TargetBox
    popup: TargetBox
    motion_top: int
    motion_width: int
    motion_height: int
    motion_step: int
    motion_travel: int
    style: _Style


@dataclass(frozen=True)
class _FramePlan:
    target_state: TargetState
    has_popup: bool = False
    animation_phase: int | None = None
    running: bool = True


def make_scenes(seed: int) -> tuple[Scene, ...]:
    """Build one deterministic scene for every offline cadence family."""
    randomizer = random.Random(seed)
    builders = (
        (SCENE_NAMES[0], _transient_plans),
        (SCENE_NAMES[1], _sustained_plans),
        (SCENE_NAMES[2], _vanishing_plans),
        (SCENE_NAMES[3], _delayed_plans),
        (SCENE_NAMES[4], _animation_plans),
        (SCENE_NAMES[5], _unchanged_plans),
    )

    return tuple(_build_scene(name, randomizer, plans) for name, plans in builders)


def _build_scene(
    name: str,
    randomizer: random.Random,
    make_plans: Callable[[random.Random], tuple[_FramePlan, ...]],
) -> Scene:
    layout = _random_layout(randomizer)
    plans = make_plans(randomizer)
    samples: list[Sample] = []
    previous_crop: bytes | None = None
    for index, plan in enumerate(plans):
        image = _render_frame(layout, plan)
        crop = image.crop(layout.target).tobytes()
        settled = previous_crop is None or crop == previous_crop
        available = plan.target_state == "enabled" and not plan.has_popup
        samples.append(
            Sample(
                milliseconds=index * FRAME_INTERVAL_IN_MS,
                image=image,
                target=layout.target,
                available=available,
                running=plan.running,
                settled=settled,
            )
        )
        previous_crop = crop

    return Scene(name, tuple(samples))


def _transient_plans(randomizer: random.Random) -> tuple[_FramePlan, ...]:
    start = randomizer.randint(2, 5)
    end = start + randomizer.randint(2, 3)
    return tuple(_FramePlan("enabled", has_popup=start <= index < end) for index in range(FRAME_COUNT))


def _sustained_plans(randomizer: random.Random) -> tuple[_FramePlan, ...]:
    start = randomizer.randint(2, 8)
    stop = randomizer.randint(24, 27)
    return tuple(
        _FramePlan("enabled", has_popup=index >= start, running=index < stop)
        for index in range(FRAME_COUNT)
    )


def _vanishing_plans(randomizer: random.Random) -> tuple[_FramePlan, ...]:
    vanish_at = randomizer.randint(4, 23)
    return tuple(_FramePlan("absent" if index >= vanish_at else "enabled") for index in range(FRAME_COUNT))


def _delayed_plans(randomizer: random.Random) -> tuple[_FramePlan, ...]:
    enable_at = randomizer.randint(4, 23)
    return tuple(
        _FramePlan("enabled" if index >= enable_at else "disabled")
        for index in range(FRAME_COUNT)
    )


def _animation_plans(_randomizer: random.Random) -> tuple[_FramePlan, ...]:
    return tuple(_FramePlan("enabled", animation_phase=index) for index in range(FRAME_COUNT))


def _unchanged_plans(_randomizer: random.Random) -> tuple[_FramePlan, ...]:
    return tuple(_FramePlan("enabled") for _ in range(FRAME_COUNT))


def _random_layout(randomizer: random.Random) -> _Layout:
    width = randomizer.randint(14, 19)
    height = randomizer.randint(10, 13)
    left = randomizer.randint(4, IMAGE_WIDTH - width - 4)
    top = randomizer.randint(TARGET_TOP_MARGIN, IMAGE_HEIGHT - height - 4)
    target = (left, top, left + width, top + height)
    expand_x = randomizer.randint(2, 3)
    expand_y = randomizer.randint(2, 3)
    popup = (
        max(0, left - expand_x),
        max(0, top - expand_y),
        min(IMAGE_WIDTH, left + width + expand_x),
        min(IMAGE_HEIGHT, top + height + expand_y),
    )
    motion_width = randomizer.randint(8, 12)
    motion_height = 4
    motion_top = randomizer.randint(1, 3)
    motion_step = randomizer.randint(4, 7)
    motion_travel = IMAGE_WIDTH - motion_width - 4

    return _Layout(
        target=target,
        popup=popup,
        motion_top=motion_top,
        motion_width=motion_width,
        motion_height=motion_height,
        motion_step=motion_step,
        motion_travel=motion_travel,
        style=_random_style(randomizer),
    )


def _random_style(randomizer: random.Random) -> _Style:
    base = randomizer.randint(22, 46)
    disabled = randomizer.randint(78, 102)
    return _Style(
        background=(base, base + 5, base + 11),
        ink=(10, 12, 16),
        enabled=(randomizer.randint(170, 235), randomizer.randint(170, 240), randomizer.randint(90, 210)),
        enabled_mark=(randomizer.randint(225, 255), randomizer.randint(225, 255), randomizer.randint(215, 245)),
        disabled=(disabled, disabled + 4, disabled + 9),
        disabled_mark=(randomizer.randint(32, 48), randomizer.randint(34, 50), randomizer.randint(40, 58)),
        popup=(randomizer.randint(120, 235), randomizer.randint(55, 140), randomizer.randint(50, 125)),
        popup_mark=(randomizer.randint(225, 255), randomizer.randint(225, 255), randomizer.randint(215, 250)),
        motion=(randomizer.randint(35, 95), randomizer.randint(145, 220), randomizer.randint(150, 235)),
        motion_mark=(randomizer.randint(225, 255), randomizer.randint(225, 255), randomizer.randint(225, 250)),
    )


def _render_frame(layout: _Layout, plan: _FramePlan) -> Image.Image:
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), layout.style.background)
    pen = ImageDraw.Draw(image)
    if plan.animation_phase is not None:
        _draw_motion(pen, layout, plan.animation_phase)
    if plan.target_state != "absent":
        _draw_control(pen, layout, plan)
    if plan.has_popup:
        _draw_popup(pen, layout.popup, layout.style)

    return image


def _draw_control(pen: ImageDraw.ImageDraw, layout: _Layout, plan: _FramePlan) -> None:
    left, top, right, bottom = layout.target
    style = layout.style
    is_enabled = plan.target_state == "enabled"
    fill = style.enabled if is_enabled else style.disabled
    pen.rectangle([left, top, right - 1, bottom - 1], fill=fill, outline=style.ink)
    if is_enabled:
        middle = (top + bottom) // 2
        pen.line([(left + 3, middle), (left + 6, middle + 3), (right - 4, middle - 3)],
                 fill=style.enabled_mark, width=2)
        return

    pen.line([(left + 3, top + 2), (right - 4, bottom - 3)], fill=style.disabled_mark)
    pen.line([(right - 4, top + 2), (left + 3, bottom - 3)], fill=style.disabled_mark)


def _draw_popup(pen: ImageDraw.ImageDraw, box: TargetBox, style: _Style) -> None:
    left, top, right, bottom = box
    pen.rectangle([left, top, right - 1, bottom - 1], fill=style.popup, outline=style.ink)
    middle = (top + bottom) // 2
    pen.line([(left + 4, middle), (right - 5, middle)], fill=style.popup_mark, width=2)


def _draw_motion(pen: ImageDraw.ImageDraw, layout: _Layout, phase: int) -> None:
    offset = (phase * layout.motion_step) % layout.motion_travel
    left = 2 + offset
    top = layout.motion_top
    right = left + layout.motion_width
    bottom = top + layout.motion_height
    pen.rectangle([left, top, right - 1, bottom - 1], fill=layout.style.motion)
    pen.rectangle([left + 2, top + 1, left + 4, top + 2], fill=layout.style.motion_mark)
