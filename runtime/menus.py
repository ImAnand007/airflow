from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from . import liveapps
from .axtree import note_context_menu
from .controls import CHOICE_ROLES, opens_a_menu
from .menucontrols import ITEM_ROLE, held, open_menus
from .snapshot import Element

MENU_ANCESTORS = 40     # how far up from an element the menu's holder is looked for: a page nests deep

UNANSWERED_WAIT_S = 0.3
UNANNOUNCED_WAIT_S = 0.2     # a link of a page's menu bar is written like a header, and opens nothing


class MenuAX(Protocol):
    def attr(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host decodes it."""
        ...

    def attr_raw(self, handle: object, name: str) -> object:
        """One attribute of an element, as the host returns it."""
        ...

    def attrs(self, handle: object, names: Sequence[str]) -> Mapping[str, object]:
        """Several attributes of an element in one read."""
        ...

    def app_element(self, pid: int) -> object:
        """The application element of a process."""
        ...


class MenuReader(Protocol):
    ax: MenuAX


@dataclass(frozen=True)
class MenuLookup:
    reader: MenuReader
    handles: list[object]
    pid: int | None
    wait_s: float
    poll_s: float
    should_stop: Callable[[], bool]
    point: tuple[float, float] | None = None
    already: tuple[object, ...] = ()


def for_press(lookup: MenuLookup, control: Element) -> MenuLookup | None:
    """What to look for once a control is pressed, asked before the press.

    A page can keep the menus of its bar in its tree while they are closed, or show one all the time, so the ones that
    can be read before the press are not what it opens.

    Args:
        lookup: Where to look for the menu of the control.
        control: The control that will be pressed.

    Returns:
        The lookup to make after the press, or None when the control opens no menu.
    """
    if not opens_a_menu(control.role, control.kind, control.in_web):
        return None
    if control.role in CHOICE_ROLES:
        return lookup

    wait_s = lookup.wait_s if announces_a_menu(lookup.reader.ax, control.handle) else UNANNOUNCED_WAIT_S
    already = [menu for handle in _menu_candidates(lookup) for menu in _readable_menus(lookup.reader, handle)]
    return replace(lookup, handles=_holders(lookup.reader, control.handle), already=tuple(already),
                   wait_s=min(wait_s, lookup.wait_s))


def announces_a_menu(ax: MenuAX, handle: object) -> bool:
    """Whether a header or an item says that it opens a menu, or that it has one open or closed."""
    attributes = ax.attrs(handle, ("AXHasPopup", "AXExpanded")) or {}
    return bool(attributes.get("AXHasPopup")) or attributes.get("AXExpanded") is not None


def note_open_menu(lookup: MenuLookup) -> object | None:
    """Find the menu the app is showing and note it, so the next read lists its items.

    The menu a secondary click shows hangs from wherever the app puts it, so the element, its
    holders, the keyboard's element and its holders, the target window, the app and a hit test at
    the click point are all tried, and a holder the app moves to while the menu opens is looked at
    again.

    Args:
        lookup: The reader, the element the menu was asked of, and where else to look for it.

    Returns:
        The element the open menu hangs from, or None when none can be read.
    """
    began = time.monotonic()
    # An element given with no holder may be in a page that answers nothing while its menu is open.
    walks_at = began + (UNANSWERED_WAIT_S if len(lookup.handles) == 1 else 0.0)
    while True:
        if (handle := _note_first(lookup, _hit_candidates(lookup))) is not None:
            return handle
        if time.monotonic() >= walks_at and (handle := _note_first(lookup, _menu_candidates(lookup))) is not None:
            return handle
        if time.monotonic() >= began + lookup.wait_s or lookup.should_stop():
            return _note_first(lookup, _hit_candidates(lookup))
        time.sleep(lookup.poll_s)


def _note_first(lookup: MenuLookup, candidates: list[object]) -> object | None:
    """Note the menu a candidate shows; the app may move it while it opens, so look again each time."""
    for handle in candidates:
        if any(menu not in lookup.already for menu in _readable_menus(lookup.reader, handle)):
            note_context_menu(handle, _asked(lookup.handles), _window_pid(lookup), lookup.already, lookup.pid)
            return handle

    return None


def _window_pid(lookup: MenuLookup) -> int | None:
    """The app, when the menu it shows is a window of its own and not a part of its page."""
    is_shown = lookup.pid and liveapps.open_menu_center(lookup.reader, int(lookup.pid)) is not None
    return int(lookup.pid) if is_shown else None


def _asked(handles: list[object]) -> object | None:
    """The element the menu was asked of: the head of the chain the executor walked."""
    return handles[0] if handles else None


def _menu_candidates(lookup: MenuLookup) -> list[object]:
    """Where the app may hang the menu it just showed: the element and its holders, the keyboard's
    element and its holders, the target window and the app."""
    is_alone = len(lookup.handles) == 1
    candidates = _holders(lookup.reader, lookup.handles[0]) if is_alone else _present(lookup.handles)
    if not lookup.pid:
        return candidates

    app = lookup.reader.ax.app_element(int(lookup.pid))
    focused = lookup.reader.ax.attr_raw(app, "AXFocusedUIElement")
    candidates += [focused, app, _window(lookup.reader, app)]
    candidates += _holders(lookup.reader, focused)

    return _present(candidates)


def _window(reader: MenuReader, app: object) -> object | None:
    window = reader.ax.attr_raw(app, "AXFocusedWindow")
    if window is not None:
        return window
    windows = reader.ax.attr_raw(app, "AXWindows") or ()
    return next(iter(windows), None)


def _hit_candidates(lookup: MenuLookup) -> list[object]:
    """What accessibility finds at the click point, or inside the menu on the screen, and what holds it."""
    if not lookup.pid:
        return []
    point = lookup.point or liveapps.open_menu_center(lookup.reader, int(lookup.pid))
    if point is None:
        return []
    from . import pointwords
    try:
        hit = pointwords.element_at(lookup.reader, int(lookup.pid), point[0], point[1])
    except Exception:  # noqa: BLE001  a hit test that fails finds nothing
        return []
    return _present(_holders(lookup.reader, hit))


def _holders(reader: MenuReader, handle: object) -> list[object]:
    """The element and the elements it is inside, nearest first, up to MENU_ANCESTORS."""
    out, current = [], handle
    while current is not None and len(out) <= MENU_ANCESTORS:
        out.append(current)
        try:
            current = reader.ax.attr_raw(current, "AXParent")
        except Exception:  # noqa: BLE001  an element gone with its app ends the walk
            break
    return out


def _present(handles: list[object]) -> list[object]:
    return [handle for handle in handles if handle is not None]


def _readable_menus(reader: MenuReader, handle: object) -> list[object]:
    try:
        return [menu for menu in open_menus(reader.ax, handle) if _lists_items(reader.ax, menu)]
    except Exception:  # noqa: BLE001  the element went with its app
        return []


def _lists_items(ax: MenuAX, menu: object) -> bool:
    """Whether the menu lists an item that can be read and chosen; a menu still filling is not open yet."""
    return any(attributes.get("AXRole") == ITEM_ROLE and str(attributes.get("AXTitle") or "").strip()
               for _, attributes in held(ax, menu))
