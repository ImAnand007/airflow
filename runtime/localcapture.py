from __future__ import annotations

from dataclasses import dataclass

from .snapshot import Snapshot
from .host import Pixels
from .picturescreen import PictureScreen, Reader


@dataclass(frozen=True)
class LocalCapture:
    image: object
    frame: list[float]
    number: int
    pixels: Pixels
    pid: int
    bundle_id: str


def snapshot_pid(snapshot: Snapshot) -> int | None:
    """The snapshot's valid process id, or None when it is missing or malformed."""
    app = snapshot.app
    if not isinstance(app, dict):
        return None

    pid = app.get("pid")
    if type(pid) is not int or pid <= 0:
        return None

    return pid


def _window_identity(snapshot: Snapshot) -> tuple[int, str] | None:
    app = snapshot.app
    if not isinstance(app, dict):
        return None

    pid = snapshot_pid(snapshot)
    bundle = app.get("bundle_id")
    if pid is None or not isinstance(bundle, str) or not bundle:
        return None

    return pid, bundle


def _screen(reader: Reader | None) -> PictureScreen | None:
    if reader is None:
        return None

    return PictureScreen(reader, lambda: True)


def capture(snapshot: Snapshot, reader: Reader | None) -> LocalCapture | None:
    """Capture the exact window bound to the snapshot after its pre and post checks."""
    identity = _window_identity(snapshot)
    if identity is None:
        return None

    screen = _screen(reader)
    if screen is None:
        return None

    captured = screen.capture(snapshot)
    if captured is None or captured.number is None:
        return None

    pid, bundle_id = identity
    return LocalCapture(captured.image, captured.frame, captured.number, captured.pixels, pid, bundle_id)


def is_current(captured: LocalCapture, snapshot: Snapshot, reader: Reader | None) -> bool:
    """Whether the captured window is still the verified one after reading or pointing."""
    if reader is None or _window_identity(snapshot) != (captured.pid, captured.bundle_id):
        return False

    screen = PictureScreen(reader, lambda: True, lambda: captured.pixels)
    return screen.is_current(snapshot, (captured.number, captured.frame))
