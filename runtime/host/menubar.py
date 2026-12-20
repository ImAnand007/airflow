from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Protocol

from vendor.opendive.mac import tree

SYSTEM_MENU_OWNERS = frozenset({"com.apple.controlcenter", "com.apple.systemuiserver"})
MAXIMUM_ITEMS = 64
ATTRIBUTES = ("AXRole", "AXIdentifier", "AXTitle", "AXDescription", "AXHidden", "AXFrame", "AXPosition", "AXSize")


class Accessibility(Protocol):
    def app_element(self, pid: int) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]: ...


class Reader(Protocol):
    ax: Accessibility

    def running_apps(self) -> list[dict[str, object]]: ...


def _items(access: Accessibility, process: int) -> Iterator[object]:
    application = access.app_element(process)
    bar = access.attr_raw(application, "AXExtrasMenuBar")
    if bar is None:
        return
    children = access.attr_raw(bar, "AXChildren")
    if children is not None:
        yield from children[:MAXIMUM_ITEMS]


def _owners(reader: Reader) -> Iterator[int]:
    for app in reader.running_apps():
        process = app.get("pid")
        if not isinstance(process, int) or isinstance(process, bool) or process <= 0:
            continue
        if str(app.get("bundle_id")).casefold() in SYSTEM_MENU_OWNERS:
            yield process


def _visible(attributes: dict[str, object]) -> list[float] | None:
    if attributes.get("AXRole") != "AXMenuBarItem" or attributes.get("AXHidden"):
        return None

    frame = tree.frame_of(attributes)
    if not tree.has_area(frame) or not all(math.isfinite(value) for value in frame):
        return None
    return frame


def status_items(reader: Reader) -> Iterator[tuple[list[float], tuple[str, ...]]]:
    """Read system status labels and geometry without exposing actionable handles."""
    handles = (handle for pid in _owners(reader) for handle in _items(reader.ax, pid))
    for handle in handles:
        raw = reader.ax.attrs(handle, list(ATTRIBUTES))
        frame = _visible(raw)
        if not frame:
            continue

        identifier = raw.get("AXIdentifier")
        suffix = identifier.split(".")[-1] if isinstance(identifier, str) else ""
        labels = (suffix, raw.get("AXTitle"), raw.get("AXDescription"))
        yield frame, tuple(label for label in labels if isinstance(label, str) and label)
