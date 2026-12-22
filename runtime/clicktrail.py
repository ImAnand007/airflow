from __future__ import annotations

from dataclasses import dataclass
from math import dist
from typing import TYPE_CHECKING

from . import clickmark

if TYPE_CHECKING:
    from collections.abc import Sequence

    from PIL import Image

    from .picturebudget import PictureContext
    from .pictureencoding import Picture

TILE_SIZE = (150, 110)
CAPTION_HEIGHT = 18
GAP = 8
MOST_TILES = 12
SAME_POINT_DISTANCE = 24
BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)
HINT = ("Under the window are small pieces of earlier pictures: what each point you clicked showed right after its "
        "click, oldest first, with its x y. It may be hidden again now, so use them to remember it.")


@dataclass(frozen=True)
class Tile:
    mark: clickmark.ClickMark
    spot: tuple[int, int]
    image: Image.Image


class ClickTrail:
    def __init__(self) -> None:
        self._waiting: list[clickmark.ClickMark] = []
        self._tiles: list[Tile] = []

    def clicked(self, mark: clickmark.ClickMark) -> None:
        """Remember a click whose place the next picture shows."""
        self._waiting.append(mark)

    def seen_in(self, picture: Picture, context: PictureContext | None) -> None:
        """Keep what the places clicked since the last picture show in this one, and forget those of another view."""
        waiting, self._waiting = self._waiting, []
        self._tiles = [tile for tile in self._tiles if clickmark.spot_in(tile.mark, context, picture) == tile.spot]
        spots = [(mark, clickmark.spot_in(mark, context, picture)) for mark in waiting]
        shown = picture.image() if any(spot is not None for _, spot in spots) else None
        if shown is None:
            return

        self._tiles += [Tile(mark, spot, _piece(shown, spot)) for mark, spot in spots if spot is not None]
        self._tiles = self._tiles[-MOST_TILES:]

    def strip(self, width: int) -> Image.Image | None:
        """The pieces kept, laid out under a picture this wide, once a click went back to a place already clicked."""
        if not _goes_back([tile.spot for tile in self._tiles]):
            return None

        return _laid_out(self._tiles, max(1, width // (TILE_SIZE[0] + GAP)))


def is_told(notes: Sequence[str] | None) -> bool:
    """Whether a turn carries the trail, so what it shows has to be put together before answering."""
    return any(HINT in note for note in notes or ())


def _goes_back(spots: Sequence[tuple[int, int]]) -> bool:
    return any(dist(spot, earlier) <= SAME_POINT_DISTANCE
               for index, spot in enumerate(spots) for earlier in spots[:index])


def _piece(shown: Image.Image, spot: tuple[int, int]) -> Image.Image:
    left, top = spot[0] - TILE_SIZE[0] // 2, spot[1] - TILE_SIZE[1] // 2

    return shown.crop((left, top, left + TILE_SIZE[0], top + TILE_SIZE[1]))


def _laid_out(tiles: Sequence[Tile], columns: int) -> Image.Image:
    from PIL import Image, ImageDraw

    width, height = TILE_SIZE[0] + GAP, TILE_SIZE[1] + CAPTION_HEIGHT + GAP
    rows = -(-len(tiles) // columns)
    strip = Image.new("RGB", (min(columns, len(tiles)) * width, rows * height), BACKGROUND)
    pen = ImageDraw.Draw(strip)
    for index, tile in enumerate(tiles):
        left, top = index % columns * width, index // columns * height
        pen.text((left + GAP // 2, top + GAP // 2), f"{index + 1}. {tile.spot[0]} {tile.spot[1]}", fill=INK)
        strip.paste(tile.image, (left, top + CAPTION_HEIGHT))

    return strip
