from __future__ import annotations

from collections.abc import Callable

from benchmark.vision_scene import Scene
from runtime.host.ocr_scale import TextGraphics, scale_for_text

Grab = Callable[[int], tuple[object, list[float]]]
GrabFactory = Callable[[Scene], Grab]
Allowed = Callable[[], bool]
Scaler = Callable[[object, list[float]], object]


def allow_looking() -> bool:
    """Allow reading an in-memory synthetic window without querying the screen."""
    return True


def deny_looking() -> bool:
    """Deny looking so the suppression path can be measured."""
    return False


def memory_grab_for(scene: Scene) -> Grab:
    """Return a grab that serves the scene image and frame that are already in memory."""
    frame = [float(value) for value in scene.frame]

    def grab(pid: int) -> tuple[object, list[float]]:
        return scene.image, list(frame)

    return grab


def scaler_for(scaler: Scaler | None, graphics: TextGraphics | None) -> Scaler:
    """Return the injected scaler or the production text scaler with optional graphics."""
    if scaler is not None:
        return scaler

    if graphics is None:
        return scale_for_text

    def scale_with_graphics(image: object, frame: list[float]) -> object:
        return scale_for_text(image, frame, graphics=graphics)

    return scale_with_graphics


def scale_grab_factory(grab_factory: GrabFactory, scaler: Scaler) -> GrabFactory:
    """Return a grab factory that scales each grabbed image before OCR reads it."""
    def factory(scene: Scene) -> Grab:
        return scaled_grab(grab_factory(scene), scaler)

    return factory


def scaled_grab(grab: Grab, scaler: Scaler) -> Grab:
    """Return a grab that scales the image and keeps the window frame."""
    def scaled(pid: int) -> tuple[object, list[float]]:
        image, frame = grab(pid)

        return scaler(image, frame), frame

    return scaled
