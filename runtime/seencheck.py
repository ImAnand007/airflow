from __future__ import annotations

from collections.abc import Sequence

from . import ground, pointwords
from .actions import Action
from .snapshot import Element, Snapshot
from .droprisk import grip
from .pointrules import ReadPoint

STALE_SEEN = "the element read from the screen changed before dispatch"


def normalize(text: str | None) -> str:
    """Collapse whitespace so a label read twice is compared as words, not spacing."""
    return " ".join(str(text or "").split())


def matches_label(expected: str | None, words: str | None) -> bool:
    """Whether the fresh words still name exactly the expected label, never a mixed one."""
    target = normalize(expected)
    read = normalize(words)
    if not target or not read:
        return False

    if read == target:
        return True

    pieces = [normalize(piece) for piece in read.split("|")]
    pieces = [piece for piece in pieces if piece]

    return bool(pieces) and all(piece == target for piece in pieces)


def has_usable_frame(target: Element) -> bool:
    """Whether a seen target has a finite frame with a positive size."""
    return ground.is_frame(target.frame)


def read_under(reader: object, pid: int | None, target: Element,
               read: ReadPoint | None) -> pointwords.Under | None:
    """Read what is under a seen target's centre, or None when its frame cannot be trusted."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if not has_usable_frame(target):
        return None

    x, y = grip(target)

    try:
        under = read(reader, pid, x, y) if read is not None else pointwords.under(reader, pid, x, y)
    except Exception:  # noqa: BLE001 - an injected reader that fails is an unavailable read
        return None

    if not isinstance(under, pointwords.Under):
        return None

    return under


def fresh_words(reader: object, pid: int | None, target: Element,
                read: ReadPoint | None) -> str:
    """The words read under a seen target, empty when the point could not be read."""
    under = read_under(reader, pid, target, read)
    if under is None or not under.readable or not under.inside:
        return ""

    return under.words


def verify_target(reader: object, pid: int | None, target: Element,
                  read: ReadPoint | None) -> str | None:
    """STALE_SEEN when a seen target cannot be proven fresh at its place, else None."""
    if not normalize(target.label):
        return STALE_SEEN

    under = read_under(reader, pid, target, read)
    if under is None or not under.readable or not under.inside:
        return STALE_SEEN
    if not matches_label(target.label, under.words):
        return STALE_SEEN
    if under.name and not matches_label(target.label, under.name):
        return STALE_SEEN

    return None


def verify_targets(targets: Sequence[Element], reader: object, pid: int | None,
                   read: ReadPoint | None) -> str | None:
    """STALE_SEEN when any seen endpoint no longer matches its fresh reading, else None."""
    for target in targets:
        reason = verify_target(reader, pid, target, read)
        if reason is not None:
            return reason

    return None


def _offset_destinations(action: Action, source: Element, snapshot: Snapshot) -> list[Element]:
    if not ground.is_frame(source.frame):
        return []

    start_x, start_y = grip(source)
    end_x, end_y = start_x + (action.dx or 0), start_y + (action.dy or 0)
    found = []
    for element in snapshot.elements:
        if not element.seen or not ground.is_frame(element.frame):
            continue

        left, top, width, height = element.frame
        if left <= end_x <= left + width and top <= end_y <= top + height:
            found.append(element)

    return found


def seen_targets(action: Action, snapshot: Snapshot | None) -> tuple[Element, ...]:
    """The seen elements an element-targeted action still relies on before dispatch."""
    if action.start is not None or snapshot is None:
        return ()

    targets: list[Element] = []
    for number in (action.target, action.target2):
        element = snapshot.get(number) if number is not None else None
        if element is not None and element.seen:
            targets.append(element)

    if action.verb == "drag" and action.target2 is None and action.dx is not None and action.dy is not None:
        source = snapshot.get(action.target) if action.target is not None else None
        if source is not None:
            for element in _offset_destinations(action, source, snapshot):
                if element not in targets:
                    targets.append(element)

    return tuple(targets)
