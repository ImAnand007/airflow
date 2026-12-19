from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from benchmark import frames, retina
from runtime.axtree import Element, Snapshot
from runtime.lang import fold

SCALES = (2, 1)
NEGATIVE_ORIGIN: tuple[float, float] = (-320.0, -180.0)
KNOWN_AX_LABEL = "Save"
WINDOW_WIDTH_IN_POINTS = frames.WINDOW_WIDTH_IN_POINTS
WINDOW_HEIGHT_IN_POINTS = frames.WINDOW_HEIGHT_IN_POINTS
APP_NAME = "Editor"
BUNDLE_ID = "com.example.editor"
PID = 7
WINDOW_NAME = "Synthetic window"


@dataclass(frozen=True)
class TruthLabel:
    text: str
    frame: tuple[float, float, float, float]
    is_known_in_ax: bool = False


@dataclass(frozen=True)
class Scene:
    name: str
    scale: int
    image: object
    frame: tuple[float, float, float, float]
    image_width: int
    image_height: int
    labels: tuple[TruthLabel, ...]
    bitmap: object | None = None


@dataclass(frozen=True)
class LabelScore:
    expected: int
    matched: int
    missing: int
    unmatched: int
    wrong_position: int


def build_scene(scale: int, origin: tuple[float, float] = NEGATIVE_ORIGIN) -> Scene:
    """Render a synthetic window in memory at 2x or 1x with its screen frame and truth boxes."""
    if scale not in SCALES:
        raise ValueError(f"scale must be one of {SCALES}")

    picture = _render_picture(scale)
    bitmap, image = retina._memory_image(picture)
    frame = (float(origin[0]), float(origin[1]), float(WINDOW_WIDTH_IN_POINTS), float(WINDOW_HEIGHT_IN_POINTS))
    labels = tuple(_truth_label(label, index, origin) for index, label in enumerate(retina.EXPECTED_LABELS))

    return Scene(name=f"{scale}x", scale=scale, image=image, frame=frame, image_width=picture.width,
                 image_height=picture.height, labels=labels, bitmap=bitmap)


def snapshot_for(scene: Scene) -> Snapshot:
    """Build a fresh snapshot whose accessibility tree already names the scene's known labels."""
    known = [label for label in scene.labels if label.is_known_in_ax]
    elements = [Element(id=index, role="AXButton", kind="button", label=label.text, frame=list(label.frame))
                for index, label in enumerate(known, start=1)]
    app = {"name": APP_NAME, "bundle_id": BUNDLE_ID, "pid": PID}

    return Snapshot(app=app, window=WINDOW_NAME, elements=elements)


def score_visible_labels(labels: Sequence[TruthLabel], added: Sequence[Element]) -> LabelScore:
    """Count expected labels matched inside their truth box and those missing, unknown or misplaced."""
    expected = [label for label in labels if not label.is_known_in_ax]
    used = [False] * len(added)
    matched = missing = wrong_position = 0
    for truth in expected:
        candidates = [index for index, element in enumerate(added)
                      if not used[index] and fold(element.label) == fold(truth.text)]

        if not candidates:
            missing += 1
            continue

        inside = [index for index in candidates if _center_inside(added[index].frame, truth.frame)]
        chosen = inside[0] if inside else candidates[0]
        used[chosen] = True

        if inside:
            matched += 1
        else:
            wrong_position += 1

    return LabelScore(expected=len(expected), matched=matched, missing=missing,
                      unmatched=used.count(False), wrong_position=wrong_position)


def _render_picture(scale: int) -> Image.Image:
    picture = retina.render_window()
    if scale == retina.SCALE:
        return picture

    width = WINDOW_WIDTH_IN_POINTS * scale
    height = WINDOW_HEIGHT_IN_POINTS * scale

    return picture.resize((width, height), Image.Resampling.LANCZOS)


def _truth_label(text: str, index: int, origin: tuple[float, float]) -> TruthLabel:
    top_in_points = retina.CONTROL_FIRST_TOP_IN_POINTS + index * retina.CONTROL_ROW_STEP_IN_POINTS
    box = _text_box_in_pixels(text, top_in_points)
    frame = (
        origin[0] + box[0] / retina.SCALE,
        origin[1] + box[1] / retina.SCALE,
        (box[2] - box[0]) / retina.SCALE,
        (box[3] - box[1]) / retina.SCALE,
    )

    return TruthLabel(text=text, frame=frame, is_known_in_ax=text == KNOWN_AX_LABEL)


def _text_box_in_pixels(text: str, top_in_points: float) -> tuple[float, float, float, float]:
    font = ImageFont.truetype(retina.FONT_PATH, retina.FONT_SIZE_IN_POINTS * retina.SCALE)
    left = retina.CONTROL_LEFT_IN_POINTS * retina.SCALE
    top = top_in_points * retina.SCALE
    width = retina.CONTROL_WIDTH_IN_POINTS * retina.SCALE
    height = retina.CONTROL_HEIGHT_IN_POINTS * retina.SCALE
    position = (left + retina.TEXT_INSET_IN_POINTS * retina.SCALE, top + height / 2)
    box = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox(position, text, font=font, anchor="lm")

    return float(box[0]), float(box[1]), float(box[2]), float(box[3])


def _center_inside(frame: object, box: tuple[float, float, float, float]) -> bool:
    if not isinstance(frame, (list, tuple)) or len(frame) != 4:
        return False

    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
           for value in frame):
        return False

    if frame[2] <= 0 or frame[3] <= 0:
        return False

    center_x = frame[0] + frame[2] / 2.0
    center_y = frame[1] + frame[3] / 2.0
    left, top, width, height = box

    return left <= center_x <= left + width and top <= center_y <= top + height
