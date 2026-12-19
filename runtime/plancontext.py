from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from . import localdraft
from .binding import Accessibility
from .localdraft import PreRead, Watch

if TYPE_CHECKING:
    from .snapshot import Snapshot


class Reader(Protocol):
    ax: Accessibility

    def front(self) -> dict | None: ...


def snapshot_is_current(snapshot: Snapshot | None, reader: Reader | None) -> bool:
    """Whether the snapshot still names the accessible app and window the reader answers,
    including a pinned background target the reader reports in front."""
    if snapshot is None or reader is None:
        return False

    pid = _app_pid(getattr(snapshot, "app", None))
    if pid <= 0 or _front_pid(reader) != pid:
        return False

    try:
        binding = getattr(snapshot, "binding", None)
        if binding is None or getattr(binding, "window", None) is None:
            return False

        accessibility = getattr(reader, "ax", None)
        if accessibility is None:
            return False

        return bool(binding.matches(accessibility, pid))
    except Exception:  # noqa: BLE001  a binding or reader that cannot be asked is not current
        return False


def read_is_current(snapshot: Snapshot | None, pre_read: PreRead | None, reader: Reader | None,
                    actions_now: int) -> bool:
    """Whether a read, its pre-read record and its accessible app and window still stand."""
    if snapshot is None or pre_read is None or reader is None:
        return False

    pid = _app_pid(getattr(snapshot, "app", None))
    pre_read_pid = _positive_int(getattr(pre_read, "pid", None))
    if pre_read_pid <= 0 or pre_read_pid != pid:
        return False

    pre_read_mark = _positive_int(getattr(pre_read, "mark", None))
    if pre_read_mark <= 0 or getattr(pre_read, "window", None) is None:
        return False

    watch = getattr(pre_read, "watch", None)
    if watch is None or _watch_pid(watch) != pre_read_pid or not _watch_is_live(watch):
        return False

    try:
        stands = localdraft.stands(pre_read, reader, actions_now)
    except Exception:  # noqa: BLE001  a watch or window that cannot be asked is not current
        return False

    if not stands:
        return False

    return snapshot_is_current(snapshot, reader)


def seen_is_current(seen: tuple | None, reader: Reader | None) -> bool:
    """Whether a report's seen read still matches its watch and the accessible app and window."""
    parts = _seen_parts(seen)
    if parts is None or reader is None:
        return False

    snapshot, watch, mark = parts
    if not _watch_is_current(snapshot, watch, mark):
        return False

    return snapshot_is_current(snapshot, reader)


def _seen_parts(seen: tuple | None) -> tuple[Snapshot, Watch, int] | None:
    if not isinstance(seen, tuple) or len(seen) != 2:
        return None

    snapshot, heard = seen
    if not isinstance(heard, tuple) or len(heard) != 2:
        return None

    watch, mark = heard
    valid_mark = _positive_int(mark)
    if snapshot is None or watch is None or valid_mark <= 0:
        return None

    return snapshot, watch, valid_mark


def _watch_is_current(snapshot: Snapshot, watch: Watch, mark: int) -> bool:
    pid = _app_pid(getattr(snapshot, "app", None))
    if pid <= 0 or _watch_pid(watch) != pid:
        return False

    if not _watch_is_live(watch):
        return False

    try:
        return bool(watch.has_reported(mark)) and not watch.changed_since(mark)
    except Exception:  # noqa: BLE001  a watch that cannot be asked is not current
        return False


def _front_pid(reader: Reader) -> int:
    try:
        ask = getattr(reader, "front", None)
        if not callable(ask):
            return 0

        return _app_pid(ask())
    except Exception:  # noqa: BLE001  a front app that cannot be asked is not current
        return 0


def _watch_pid(watch: object) -> int:
    try:
        return _positive_int(getattr(watch, "pid", None))
    except Exception:  # noqa: BLE001  a watch that cannot be asked is not current
        return 0


def _watch_is_live(watch: object) -> bool:
    try:
        return bool(getattr(watch, "alive", False))
    except Exception:  # noqa: BLE001  a watch that cannot be asked is not current
        return False


def _app_pid(app: object) -> int:
    if not isinstance(app, dict):
        return 0

    try:
        return _positive_int(app.get("pid"))
    except Exception:  # noqa: BLE001  a malformed app mapping is not current
        return 0


def _positive_int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return 0

    return value
