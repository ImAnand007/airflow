from __future__ import annotations

import base64
from dataclasses import dataclass, field, replace
from io import BytesIO

from .. import controlaction, widget
from ..snapshot import Snapshot
from ..longtask import signature
from ..look import Picture

THUMBNAIL = (64, 40)
BRIGHTNESS_CHANGE = 16
CHANGED_SHARE = 0.015
MAX_EXTENSION_LENGTH = 8


def thumbnail(picture: Picture | None) -> bytes | None:
    """Sample only a picture already authorized for this turn."""
    if picture is None:
        return None

    from PIL import Image
    try:
        encoded = picture.data_url.partition(",")[2]
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as image:
            image.draft("L", THUMBNAIL)
            return image.convert("L").resize(THUMBNAIL, Image.Resampling.BOX).tobytes()
    except (OSError, ValueError):
        return None


def visibly_different(before: bytes, after: bytes) -> bool:
    """Ignore small changes such as the blinking cursor."""
    changed = sum(abs(left - right) > BRIGHTNESS_CHANGE for left, right in zip(before, after, strict=True))
    return changed >= CHANGED_SHARE * len(before)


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


@dataclass(frozen=True)
class Screen:
    tree: int
    window: int
    texts: int
    observable: bool
    pixels: bytes | None
    named_native_window: bool = False
    window_handle: object | None = field(default=None, repr=False)
    document_title: tuple[int, int] | None = field(default=None, repr=False)
    numbers: int = 0
    menus: int = 0

    @classmethod
    def read(cls, snapshot: Snapshot, picture: Picture | None) -> Screen:
        """Keep transient local fingerprints without retaining screen text in the history."""
        app = snapshot.app or {}
        window = hash((app.get("pid"), app.get("bundle_id"), snapshot.dialog))
        window_handle = snapshot.binding.window if snapshot.binding else None
        observable = bool(snapshot.texts) or any(
            widget.is_stateful(element.kind) or element.selected or element.value
            for element in snapshot.elements if not element.secure and not element.offscreen
        )

        named_native = bool(snapshot.window.strip() and window_handle is not None and snapshot.binding.page is None)
        return cls(signature(replace(snapshot, window="")), window, hash(tuple(snapshot.texts)),
                   observable, thumbnail(picture), named_native, window_handle, _document_title(snapshot),
                   controlaction.numeric_fingerprint(snapshot.elements),
                   controlaction.menu_fingerprint(snapshot.elements))

    def change(self, after: Screen) -> str:
        """Summarize the difference without revealing field values, labels or private content."""
        if self.window != after.window:
            return "The window or dialog changed."
        if self.window_handle is not None and after.window_handle is not None:
            if self.window_handle != after.window_handle:
                return "The window or dialog changed."
            if (self.document_title is not None and after.document_title is not None
                    and self.document_title[1] == after.document_title[1]
                    and self.document_title[0] != after.document_title[0]):
                return "The window title changed. Inspect the latest window."
        if self.texts != after.texts:
            return "Visible text changed. Check the latest text for the result or a rejection."
        if self.menus != after.menus:
            return "A menu item changed state. Inspect the latest controls."
        if self.numbers != after.numbers:
            return "A slider or stepper changed. Check its new value before continuing."
        if self.tree != after.tree:
            return "Controls or their state changed. Inspect the latest controls."
        if self.pixels and after.pixels and visibly_different(self.pixels, after.pixels):
            return "The drawing changed. Inspect the new picture before continuing."

        return ""
