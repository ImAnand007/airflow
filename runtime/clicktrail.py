from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import dist
from typing import TYPE_CHECKING

from . import clickmark, opened

if TYPE_CHECKING:
    from collections.abc import Sequence

    from PIL import Image

    from .picturebudget import PictureContext
    from .pictureencoding import Picture
    from .snapshot import Snapshot

TILE_SIZE = (150, 110)
CAPTION_HEIGHT = 18
GAP = 8
MOST_TILES = 32
SAME_POINT_DISTANCE = 24
LOOK_SIZE = (15, 11)
SAME_LOOK = 20     # a glow or a grid line over a piece changes it less than what is drawn on it does
BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)
PICTURE_NOTE = "The attached picture shows element"
HINT = ("Under the window are small pieces of earlier pictures: what points you clicked showed before, each with its "
        "x y, and do not show now. Use them to remember what is there.")
UNCOVER_TOGETHER = (
    "You will see, under the next picture, what each click of this reply uncovered, also what is covered again by then. "
    "So while places are still unknown, uncover all of them now, in one reply, with no look or wait: between them put any "
    "click that the window needs before it uncovers another. When every place is known, do all that is left in one reply. "
    "A command that needs only some of the places takes only those.")


@dataclass(frozen=True, eq=False)
class Tile:
    mark: clickmark.ClickMark
    spot: tuple[int, int]
    image: Image.Image
    before: Image.Image | None = None     # what a control pressed by its name showed until then
    read: Snapshot | None = None     # what it was clicked on


@dataclass(eq=False)
class ReplyClicks:
    read: Snapshot     # what its first click was made on
    tiles: list[Tile]
    goes_back: bool
    marks: list[clickmark.ClickMark] = field(default_factory=list)


class ClickTrail:
    def __init__(self) -> None:
        self._reply: ReplyClicks | None = None     # the clicks no planner turn has followed yet
        self._waiting: list[tuple[clickmark.ClickMark, Snapshot]] = []
        self._tiles: list[Tile] = []
        self._unsent: list[Tile] = []     # what a click in the middle of a reply showed, which no picture sent yet has
        self._goes_back = False

    def clicked(self, mark: clickmark.ClickMark, read: Snapshot) -> None:
        """Remember a click whose place the next picture shows, with the read it was made on."""
        self._reply = self._reply or ReplyClicks(read, self._tiles, self._goes_back)
        self._reply.marks.append(mark)
        self._waiting.append((mark, read))

    def see(self, picture: Picture, context: PictureContext | None) -> None:
        """Keep what the places clicked since the last picture show in this one."""
        waiting, self._waiting = self._waiting, []
        shown = picture.image() if waiting else None
        for mark, read in waiting if shown is not None else []:
            spot = clickmark.spot_in(mark, context, picture)
            tile = _tile(mark, spot, shown, context) if spot is not None else None
            if tile is not None:
                self._keep(replace(tile, read=read))

    def under(self, picture: Picture, context: PictureContext | None, read: Snapshot) -> Image.Image | None:
        """What clicked places showed and this picture does not, once a click went back to one or hid another."""
        self.see(picture, context)
        self._forget_what_opened(read)
        self._tiles = [tile for tile in self._tiles if clickmark.spot_in(tile.mark, context, picture) == tile.spot]
        self._goes_back = self._goes_back and bool(self._tiles)
        in_view = self._in_view_of(read) if self._goes_back or self._unsent else []
        if not in_view:
            return None

        unsent, self._unsent = self._unsent, []
        shown = picture.image() if self._goes_back or unsent else None
        if shown is None:
            return None

        hidden = [tile for tile in in_view if _is_hidden(tile, _piece(shown, tile.spot))]
        self._goes_back = self._goes_back or any(tile in unsent for tile in hidden)

        return _laid_out(hidden, max(1, picture.width // (TILE_SIZE[0] + GAP))) if self._goes_back and hidden else None

    def _forget_what_opened(self, read: Snapshot) -> None:
        """Drop the pieces of a reply that opened or closed something: its clicks did not uncover their own places."""
        reply, self._reply = self._reply, None
        if reply is None or not opened.has_opened_controls(reply.read, read, [_clicked_frame(mark) for mark in reply.marks]):
            return

        self._tiles, self._goes_back, self._unsent = reply.tiles, reply.goes_back, []

    def _in_view_of(self, read: Snapshot) -> list[Tile]:
        """The pieces of what is in front: a page or a panel that took its place did not cover the others again."""
        clicked = [_clicked_frame(tile.mark) for tile in self._tiles]
        clicked_on = {id(tile.read): tile.read for tile in self._tiles}
        left_behind = {key for key, before in clicked_on.items() if opened.has_opened_controls(before, read, clicked)}

        return [tile for tile in self._tiles if id(tile.read) not in left_behind]

    def _keep(self, tile: Tile) -> None:
        """Keep what a place shows, unless it was already seen showing that."""
        there = [earlier for earlier in self._tiles if dist(earlier.spot, tile.spot) <= SAME_POINT_DISTANCE]
        self._goes_back = self._goes_back or bool(there)
        if not any(_look_alike(earlier.image, tile.image) for earlier in there):
            self._tiles = [*self._tiles, tile][-MOST_TILES:]
            self._unsent.append(tile)


def is_told(notes: Sequence[str] | None) -> bool:
    """Whether a turn carries the trail, so what it shows has to be put together before answering."""
    return any(HINT in note for note in notes or ())


def has_picture(notes: Sequence[str] | None) -> bool:
    """Whether a picture goes with these notes: its own note is always the last one."""
    return bool(notes) and notes[-1].startswith(PICTURE_NOTE)


def is_shown(notes: Sequence[str] | None) -> bool:
    """Whether the picture's own note says it carries the trail: a page's text never does."""
    return has_picture(notes) and notes[-1].endswith(HINT)


def _tile(mark: clickmark.ClickMark, spot: tuple[int, int], shown: Image.Image,
          context: PictureContext | None) -> Tile | None:
    """What a clicked place shows, or None for a control pressed by its name that looks as it did."""
    piece = _piece(shown, spot)
    if mark.before is None:
        return Tile(mark, spot, piece)

    earlier, earlier_spot = mark.before.image(), clickmark.spot_in(mark, context, mark.before)
    if earlier is None or earlier_spot is None:
        return None
    before = _piece(earlier, earlier_spot)

    return None if _look_alike(before, piece) else Tile(mark, spot, piece, before)


def _clicked_frame(mark: clickmark.ClickMark) -> tuple[float, float, float, float]:
    """The part of the screen that the piece of a click shows."""
    window_left, window_top = mark.geometry.window_frame[:2]
    left, top = window_left + mark.window_point[0], window_top + mark.window_point[1]

    return left - TILE_SIZE[0] / 2, top - TILE_SIZE[1] / 2, TILE_SIZE[0], TILE_SIZE[1]


def _is_hidden(tile: Tile, now: Image.Image) -> bool:
    """Whether a place no longer shows what it did; a control pressed by its name also has to look as it did before."""
    return not _look_alike(tile.image, now) and (tile.before is None or _look_alike(tile.before, now))


def _piece(shown: Image.Image, spot: tuple[int, int]) -> Image.Image:
    left, top = spot[0] - TILE_SIZE[0] // 2, spot[1] - TILE_SIZE[1] // 2

    return shown.crop((left, top, left + TILE_SIZE[0], top + TILE_SIZE[1]))


def _look_alike(one: Image.Image, other: Image.Image) -> bool:
    from PIL import Image, ImageChops

    small = (image.resize(LOOK_SIZE, Image.Resampling.BOX) for image in (one, other))

    return ImageChops.difference(*small).convert("L").getextrema()[1] <= SAME_LOOK


def _laid_out(tiles: Sequence[Tile], columns: int) -> Image.Image:
    from PIL import Image, ImageDraw

    width, height = TILE_SIZE[0] + GAP, TILE_SIZE[1] + CAPTION_HEIGHT + GAP
    rows = -(-len(tiles) // columns)
    in_order = sorted(tiles, key=lambda tile: (tile.spot[1] // TILE_SIZE[1], tile.spot[0]))
    strip = Image.new("RGB", (min(columns, len(tiles)) * width, rows * height), BACKGROUND)
    pen = ImageDraw.Draw(strip)
    for index, tile in enumerate(in_order):
        left, top = index % columns * width, index // columns * height
        pen.text((left + GAP // 2, top + GAP // 2), f"{tile.spot[0]} {tile.spot[1]}", fill=INK)
        strip.paste(tile.image, (left, top + CAPTION_HEIGHT))

    return strip
