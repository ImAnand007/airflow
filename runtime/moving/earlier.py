from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .. import pointerimage
from ..perception.schema import Region
from .limits import (EARLIER_AGES_IN_SECONDS, MOST_PICTURES_KEPT, OLDEST_AGE_IN_SECONDS, SHRINK,
                     YOUNGEST_AGE_IN_SECONDS)

if TYPE_CHECKING:
    from PIL import Image

    from ..clickmark import PictureGeometry
    from ..perception.schema import View
    from ..picturescreen import Captured

CAPTION_HEIGHT = 18
CAPTION_MARGIN = 4
CAPTION = "{age:.1f} s before"
BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)


@dataclass(frozen=True)
class Kept:
    at: float
    frame: Region
    image: Image.Image


@dataclass(frozen=True)
class Shown:
    age_in_seconds: float
    image: Image.Image


class EarlierPictures:
    def __init__(self) -> None:
        """Keep the last small pictures of one window that moves by itself."""
        self._kept: deque[Kept] = deque(maxlen=MOST_PICTURES_KEPT)

    def clear(self) -> None:
        """Forget them: they are of another window, or of one that no longer moves."""
        self._kept.clear()

    def keep(self, captured: Captured, view: View) -> None:
        """Keep a small copy of a capture the watch took, when it can be drawn."""
        width, height = pointerimage.target_size(view.frame)
        size = max(1, width // SHRINK), max(1, height // SHRINK)
        image = captured.pixels.pointer_fitted_picture(captured.image, list(view.frame), size)
        if image is not None:
            self._kept.append(Kept(view.thumbnail.captured_at, view.frame, image.convert("RGB")))

    def before(self, at: float, geometry: PictureGeometry) -> list[Shown]:
        """The part of the window a picture shows, as it was some moments before it, oldest first."""
        kept = [each for each in tuple(self._kept) if each.frame == tuple(geometry.window_frame)
                and YOUNGEST_AGE_IN_SECONDS <= at - each.at <= OLDEST_AGE_IN_SECONDS]
        chosen = {min(kept, key=lambda each: abs(at - each.at - age)).at for age in EARLIER_AGES_IN_SECONDS} if kept else ()

        return [Shown(at - each.at, _part(each, geometry)) for each in kept if each.at in chosen]


def strip_of(earlier: list[Shown]) -> Image.Image:
    """The earlier pictures side by side, each with how long before it was taken over it."""
    from PIL import Image, ImageDraw

    strip = Image.new("RGB", (sum(each.image.width for each in earlier),
                              max(each.image.height for each in earlier) + CAPTION_HEIGHT), BACKGROUND)
    pen, left = ImageDraw.Draw(strip), 0
    for each in earlier:
        pen.text((left + CAPTION_MARGIN, CAPTION_MARGIN), CAPTION.format(age=each.age_in_seconds), fill=INK)
        strip.paste(each.image, (left, CAPTION_HEIGHT))
        left += each.image.width

    return strip


def _part(kept: Kept, geometry: PictureGeometry) -> Image.Image:
    """What a small picture of a window shows of the element the large one is of."""
    window, shown = geometry.window_frame, geometry.frame
    across, down = kept.image.width / window[2], kept.image.height / window[3]
    left, top = (shown[0] - window[0]) * across, (shown[1] - window[1]) * down

    return kept.image.crop((round(left), round(top), round(left + shown[2] * across), round(top + shown[3] * down)))
