from __future__ import annotations

import base64
from collections.abc import Generator, Iterator
from dataclasses import replace
from io import BytesIO

from .actions import Action
from .providers import registry
from .snapshot import Snapshot
from .surface import SURFACE_KIND

THOUSANDTHS = 1000


def in_points(lines: Generator[Action], model: str, snapshot: Snapshot | None, picture: str | None) -> Iterator[Action]:
    """The lines of a reply with every place on its picture in points.

    A model may be trained to give a place in thousandths of the picture, whatever the rulers drawn on it say. A
    number above a thousand can only be points.

    Args:
        lines: The lines as the model wrote them.
        model: The model that wrote them.
        snapshot: The read the picture belongs to.
        picture: The data URL of the picture the reply was written for.
    """
    quirk = registry.quirk_for(model)
    if snapshot is None or picture is None or quirk is None or not quirk.points_in_thousandths:
        return lines

    return _converted(lines, snapshot, _height_for_its_width(picture))


def _converted(lines: Generator[Action], snapshot: Snapshot, height_for_its_width: float) -> Iterator[Action]:
    try:
        for action in lines:
            yield _placed(action, snapshot, height_for_its_width)
    finally:
        lines.close()


def _placed(action: Action, snapshot: Snapshot, height_for_its_width: float) -> Action:
    numbers = (*(action.start or ()), *(action.end or ()))
    element = snapshot.get(action.target) if numbers and action.target is not None else None
    if element is None or element.kind != SURFACE_KIND or not element.frame or max(numbers) > THOUSANDTHS:
        return action

    width = element.frame[2]
    size = width, width * height_for_its_width
    start, end = (place and _point(place, size) for place in (action.start, action.end))

    return replace(action, start=start, end=end)


def _point(place: tuple[int, int], size: tuple[float, float]) -> tuple[int, int]:
    return round(place[0] * size[0] / THOUSANDTHS), round(place[1] * size[1] / THOUSANDTHS)


def _height_for_its_width(picture: str) -> float:
    """The shape of the whole picture: one with earlier views under it is higher than the element it shows."""
    from PIL import Image

    width, height = Image.open(BytesIO(base64.b64decode(picture.partition(",")[2]))).size

    return height / width
