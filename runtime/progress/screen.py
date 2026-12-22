from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field, replace
from io import BytesIO

from .. import controlaction, widget
from ..snapshot import Element, Snapshot
from ..longtask import signature
from ..look import Picture
from ..picturepreview import THUMBNAIL, grayscale
from . import gestures
from .messages import CONTROLS_CHANGED, DRAWING_CHANGED, MENUS_CHANGED, NUMBERS_CHANGED
from .messages import TEXT_CHANGED, TITLE_CHANGED, WINDOW_CHANGED
from .stagnation import is_only_a_clock
from .traces import Gesture

BRIGHTNESS_CHANGE = 16
MINIMUM_REGION_PIXELS = 6
LONG_LINE_SHARE = 0.015
MAX_EXTENSION_LENGTH = 8
PATH = " > "
NOT_LETTERS = re.compile(r"[\W\d_]+")


def _previews(snapshot: Snapshot, picture: Picture | None) -> tuple[bytes | None, gestures.Sample | None]:
    """Sample only a picture already authorized for this turn."""
    if picture is None:
        return None, None

    shown = gestures.surface(snapshot, picture)
    cached = picture.preview
    if cached and cached.source is picture.data_url and cached.original == (picture.width, picture.height):
        detail = gestures.Sample(shown, cached.size, cached.extent, cached.colors) if shown else None
        return cached.thumbnail, detail

    from PIL import Image
    try:
        encoded = picture.data_url.partition(",")[2]
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as image:
            detail = gestures.sample(image, shown) if shown and image.size == shown.size else None
            if not detail:
                image.draft("L", THUMBNAIL)
            return grayscale(image), detail
    except (OSError, ValueError):
        return None, None


def visibly_different(before: bytes, after: bytes) -> bool:
    """Accept a contiguous patch or long line while ignoring scattered noise and blinking carets."""
    if before == after:
        return False

    changed = bytearray(abs(left - right) > BRIGHTNESS_CHANGE for left, right in zip(before, after, strict=True))
    for index, active in enumerate(changed):
        if active and _has_region(changed, index):
            return True

    return False


def _has_region(changed: bytearray, start: int) -> bool:
    width, height = THUMBNAIL
    pending = [start]
    changed[start] = 0
    area = 0
    horizontal = vertical = False

    while pending:
        index = pending.pop()
        row, column = divmod(index, width)
        area += 1
        horizontal |= column != start % width
        vertical |= row != start // width
        if area >= LONG_LINE_SHARE * len(changed) or (area >= MINIMUM_REGION_PIXELS and horizontal and vertical):
            return True

        adjacent = (index - 1 if column else None, index + 1 if column + 1 < width else None,
                    index - width if row else None, index + width if row + 1 < height else None)
        fresh = [neighbor for neighbor in adjacent if neighbor is not None and changed[neighbor]]
        pending.extend(fresh)
        for neighbor in fresh:
            changed[neighbor] = 0

    return False


def _without_its_title(snapshot: Snapshot) -> list[Element]:
    """The controls without the menu items that repeat the window's title: a title that counts is not an effect."""
    title = snapshot.window.strip()

    return [element for element in snapshot.elements if not (title and element.label.endswith(f"{PATH}{title}"))]


def _document_title(snapshot: Snapshot) -> tuple[int, int] | None:
    binding = snapshot.binding
    if binding is None or binding.window is None or binding.page is not None:
        return None

    title = snapshot.window.rstrip()
    while title and not title[-1].isalnum():
        title = title[:-1].rstrip()

    name, separator, extension = title.rpartition(".")
    if not separator or not extension.isalpha() or len(extension) > MAX_EXTENSION_LENGTH:
        return None

    letters = "".join(character for character in name.casefold() if character.isalpha())
    if not letters:
        return None

    return hash(letters), hash(extension.casefold())


def _wording(snapshot: Snapshot) -> int:
    """What a screen says and offers without its figures: a clock, a counter or a price that ticks does not change it."""
    controls = (
        f"{element.kind} {element.label} {'' if element.secure else element.value} "
        f"{element.selected} {element.enabled} {element.marked}"
        for element in snapshot.elements if not element.offscreen and element.kind != "menu" and not element.seen
    )

    return hash(NOT_LETTERS.sub(" ", "\n".join((*snapshot.texts, *controls))))


@dataclass(frozen=True)
class Screen:
    tree: int
    window: int
    texts: int
    observable: bool
    pixels: bytes | None = field(repr=False)
    named_native_window: bool = False
    window_handle: object | None = field(default=None, repr=False)
    document_title: tuple[int, int] | None = field(default=None, repr=False)
    numbers: int = 0
    menus: int = 0
    detail: gestures.Sample | None = field(default=None, repr=False)
    appearance: int = 0
    controls: int = 0
    has_older_picture: bool = False     # taken before a step that was already judged
    wording: int = 0

    @classmethod
    def read(cls, snapshot: Snapshot, picture: Picture | None) -> Screen:
        """Keep transient local fingerprints without retaining screen text in the history."""
        texts = [text for text in snapshot.texts if not is_only_a_clock(text)]     # a read may miss one that ticks
        app = snapshot.app or {}
        window = hash((app.get("pid"), app.get("bundle_id"), snapshot.dialog))
        window_handle = snapshot.binding.window if snapshot.binding else None
        observable = bool(snapshot.texts) or any(
            widget.is_stateful(element.kind) or element.selected or element.value
            for element in snapshot.elements if not element.secure and not element.offscreen
        )

        named_native = bool(snapshot.window.strip() and window_handle is not None and snapshot.binding.page is None)
        numbers, menus = controlaction.control_fingerprints(_without_its_title(snapshot))
        pixels, detail = _previews(snapshot, picture)
        tree = signature(replace(snapshot, window="", texts=texts))
        controls = signature(replace(snapshot, window="", texts=[], placed=())) if detail and snapshot.texts else tree
        return cls(tree, window, hash((tuple(texts), snapshot.placed)), observable, pixels, named_native,
                   window_handle, _document_title(snapshot), numbers, menus, detail,
                   hash(detail.pixels) if detail else 0, controls,
                   wording=_wording(snapshot))

    def change(self, after: Screen, gesture: Gesture | None = None) -> str:
        """Summarize the difference without revealing field values, labels or hidden content."""
        if self.window != after.window:
            return WINDOW_CHANGED
        if self.window_handle is not None and after.window_handle is not None:
            if self.window_handle != after.window_handle:
                return WINDOW_CHANGED
            if (self.document_title is not None and after.document_title is not None
                    and self.document_title[1] == after.document_title[1]
                    and self.document_title[0] != after.document_title[0]):
                return TITLE_CHANGED
        if gesture and self.detail and self.menus == after.menus and self.numbers == after.numbers:
            if not after.detail:
                return ""
            if self.controls == after.controls:
                return DRAWING_CHANGED if self.detail.changed(after.detail, gesture) else ""
        if self.texts != after.texts:
            return TEXT_CHANGED
        if self.menus != after.menus:
            return MENUS_CHANGED
        if self.numbers != after.numbers:
            return NUMBERS_CHANGED
        if self.tree != after.tree:
            return CONTROLS_CHANGED
        if self.pixels and after.pixels and visibly_different(self.pixels, after.pixels):
            return DRAWING_CHANGED

        return ""

    def compared_with(self, before: Screen, change: str) -> Screen:
        """This screen with the picture the next one is compared with: the older one while nothing changed in it, and
        while a read in the middle of a reply, which carries none, is of the same window."""
        is_unpictured_step = not self.pixels and (change or before.has_older_picture) and self.is_same_window(before)
        is_still_picture = self.pixels and not change and not before.has_older_picture
        if before.pixels and (is_unpictured_step or is_still_picture):
            return replace(self, pixels=before.pixels, appearance=before.appearance,
                           has_older_picture=not self.pixels)

        return self

    def without_older_picture(self) -> Screen:
        """This screen with its own picture or none: an older one would credit a step with what others drew."""
        return replace(self, pixels=None, appearance=0, has_older_picture=False) if self.has_older_picture else self

    def says_the_same(self, after: Screen) -> bool:
        """Whether two reads differ at most in figures, in the state of a menu or in pixels."""
        return self.wording == after.wording and self.is_same_window(after)

    def is_same_window(self, other: Screen) -> bool:
        """Whether two reads are of one window of one app, under the same dialog."""
        return (self.window, self.document_title) == (other.window, other.document_title) and (
            self.window_handle == other.window_handle)

    def differs(self, after: Screen) -> bool:
        """Whether the pictures of two reads differ anywhere, whatever a step was expected to change."""
        return bool(self.detail and after.detail and self.detail.differs(after.detail))
