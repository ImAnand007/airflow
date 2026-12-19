from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from benchmark.pointer_models_schema import Frame

WIDTH = 640
HEIGHT = 400
WINDOW_COLOR = (246, 248, 252)
CHROME_COLOR = (224, 231, 241)
CONTROL_COLORS = ((42, 110, 220), (32, 158, 98), (214, 122, 24))
TEXT_COLOR = (255, 255, 255)

PAIR_LAYOUTS: tuple[tuple[str, str, tuple[str, ...], tuple[Frame, ...]], ...] = (
    (
        "toolbar",
        "vertical",
        ("Save", "Search", "Settings"),
        ((64.0, 72.0, 128.0, 64.0), (256.0, 72.0, 128.0, 64.0), (448.0, 72.0, 128.0, 64.0)),
    ),
    (
        "sidebar",
        "horizontal",
        ("Guardar", "Buscar", "Configuración"),
        ((48.0, 72.0, 168.0, 64.0), (48.0, 168.0, 168.0, 64.0), (48.0, 264.0, 168.0, 64.0)),
    ),
    (
        "actions",
        "both",
        ("Send", "Enviar", "Cancel"),
        ((48.0, 280.0, 144.0, 72.0), (248.0, 280.0, 144.0, 72.0), (448.0, 280.0, 144.0, 72.0)),
    ),
)


@dataclass(frozen=True)
class GroundTruthTarget:
    label: str
    frame: Frame


@dataclass(frozen=True)
class SyntheticScene:
    id: str
    pair_id: str
    variant: str
    image: Image.Image
    width: int
    height: int
    targets: tuple[GroundTruthTarget, ...]


def build_scenes() -> tuple[SyntheticScene, ...]:
    """Draw each paired synthetic scene pair in memory and return both variants."""
    scenes = []
    for pair_id, axis, labels, base_frames in PAIR_LAYOUTS:
        for variant in ("base", "mirror"):
            frames = _frames_for_variant(base_frames, axis, variant)
            targets = tuple(GroundTruthTarget(label, frame) for label, frame in zip(labels, frames, strict=True))
            image = _render_scene(frames, labels)
            scene = SyntheticScene(
                id=f"{pair_id}-{variant}",
                pair_id=pair_id,
                variant=variant,
                image=image,
                width=WIDTH,
                height=HEIGHT,
                targets=targets,
            )
            scenes.append(scene)
    return tuple(scenes)


def _frames_for_variant(frames: tuple[Frame, ...], axis: str, variant: str) -> tuple[Frame, ...]:
    if variant == "base":
        return frames

    return tuple(_mirror_frame(frame, axis) for frame in frames)


def _mirror_frame(frame: Frame, axis: str) -> Frame:
    left, top, width, height = frame
    if axis in ("horizontal", "both"):
        left = WIDTH - left - width
    if axis in ("vertical", "both"):
        top = HEIGHT - top - height
    return (left, top, width, height)


def _render_scene(frames: tuple[Frame, ...], labels: tuple[str, ...]) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), WINDOW_COLOR)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, WIDTH, 36), fill=CHROME_COLOR)
    pen.line((0, 36, WIDTH, 36), fill=(176, 187, 204), width=2)
    font = ImageFont.load_default()
    for index, (frame, label) in enumerate(zip(frames, labels, strict=True)):
        _draw_control(pen, font, frame, label, CONTROL_COLORS[index % len(CONTROL_COLORS)])
    return image


def _draw_control(pen: ImageDraw.ImageDraw, font: ImageFont.ImageFont, frame: Frame, label: str,
                  color: tuple[int, int, int]) -> None:
    left, top, width, height = frame
    box = (left, top, left + width, top + height)
    pen.rounded_rectangle(box, radius=12, fill=color, outline=(24, 32, 48), width=2)
    text_box = pen.textbbox((0, 0), label, font=font)
    text_width = text_box[2] - text_box[0]
    text_height = text_box[3] - text_box[1]
    across = left + (width - text_width) / 2 - text_box[0]
    down = top + (height - text_height) / 2 - text_box[1]
    pen.text((across, down), label, fill=TEXT_COLOR, font=font)


def validate_scenes(scenes: Sequence[SyntheticScene]) -> None:
    """Reject an empty scene list or scenes with invalid names, images or targets.

    Args:
        scenes: Synthetic scenes to score.

    Raises:
        ValueError: If a scene is incomplete, duplicated or has an out-of-bounds target.
    """
    if not scenes:
        raise ValueError("at least one synthetic scene is required")

    ids = [scene.id for scene in scenes]
    if any(not scene_id.strip() for scene_id in ids) or len(set(ids)) != len(ids):
        raise ValueError("scene ids must be non-empty and unique")

    for scene in scenes:
        _validate_scene(scene)


def _validate_scene(scene: SyntheticScene) -> None:
    if scene.width < 1 or scene.height < 1:
        raise ValueError(f"{scene.id}: width and height must be positive")

    if not scene.pair_id.strip() or not scene.variant.strip():
        raise ValueError(f"{scene.id}: pair_id and variant are required")

    if scene.image.mode != "RGB" or scene.image.size != (scene.width, scene.height):
        raise ValueError(f"{scene.id}: image must be RGB with the scene size")

    if not scene.targets:
        raise ValueError(f"{scene.id}: a scene needs targets")

    labels = [target.label for target in scene.targets]
    if any(not label.strip() for label in labels) or len(set(labels)) != len(labels):
        raise ValueError(f"{scene.id}: target labels must be non-empty and unique")

    for target in scene.targets:
        _validate_target(scene, target)


def _validate_target(scene: SyntheticScene, target: GroundTruthTarget) -> None:
    left, top, width, height = target.frame
    if width <= 0 or height <= 0:
        raise ValueError(f"{scene.id}: target {target.label} needs a positive size")

    if left < 0 or top < 0 or left + width > scene.width or top + height > scene.height:
        raise ValueError(f"{scene.id}: target {target.label} lies outside the scene")
