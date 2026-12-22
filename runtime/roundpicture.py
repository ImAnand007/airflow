from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from threading import Thread

from . import clickmark
from .look import Picture, PictureRequest
from .picturebudget import PictureContext, still_matches, take_context
from .pictureencoding import marked_copy
from .snapshot import Snapshot


def start(pictures: PictureRequest | None, binding: Snapshot | None,
          wanted: bool) -> "AheadPicture | None":
    """Begin a picture of `binding` on a worker while the round finishes its own reads.

    Args:
        pictures: The request that owns the capture budget and the identity checks.
        binding: The earlier read the capture is bound to, or None when there is none.
        wanted: Whether this round is going to be given a picture at all.

    Returns:
        A pending take, or None when no picture is wanted or the earlier read cannot bind one.
    """
    if pictures is None or binding is None or not wanted:
        return None

    context = take_context(binding)
    if context is None:
        return None

    return AheadPicture(pictures, binding, context)


@dataclass
class AheadPicture:
    pictures: PictureRequest
    binding: Snapshot
    context: PictureContext
    _captured: Future = field(default_factory=Future, init=False, repr=False)

    def __post_init__(self) -> None:
        Thread(target=self._capture, name="round-picture", daemon=True).start()

    def _capture(self) -> None:
        try:
            self._captured.set_result(self.pictures.take(self.binding))
        except Exception:  # noqa: BLE001  a failed capture is taken again the ordinary way
            self._captured.set_result(None)

    def take(self, snapshot: Snapshot, heard: tuple | None) -> Picture | None:
        """The captured picture bound to this read, or one taken the ordinary way.

        A capture whose identity no longer holds this read is dropped, never sent: the read is
        compared with the exact process, window and document the picture was taken for.
        """
        picture = self.result()
        if picture is not None and still_matches(snapshot, self.context):
            return picture

        return self.pictures.take_reusing(snapshot, heard)

    def result(self) -> Picture | None:
        """The captured picture once its thread is done, or None when it could not be taken."""
        try:
            return self._captured.result()
        except Exception:  # noqa: BLE001  a failure here is not a reason to lose the round
            return None


def take(ahead: AheadPicture | None, pictures: PictureRequest, snapshot: Snapshot,
         heard: tuple | None) -> Picture | None:
    """Use the picture prepared ahead of this round, else take one the ordinary way."""
    if ahead is None:
        return pictures.take_reusing(snapshot, heard)

    return ahead.take(snapshot, heard)


def behind_menu(pictures: PictureRequest | None, snapshot: Snapshot) -> Picture | None:
    """The last picture sent in this task, from before an open menu, with the place marked when it was opened at one.

    No picture is taken while a menu is open, so without this one the planner cannot tell what the menu acts on. A menu
    opened by its name brings one only over a drawn surface, whose contents no list has. A turn with neither a picture
    nor a menu forgets it: by then the screen has moved on.
    """
    if pictures is not None and not snapshot.context_menu:
        pictures.last_sent = None

    sent = pictures.last_sent if pictures is not None else None
    if sent is None or sent[0].geometry is None or not pictures.screen.is_enabled():
        return None

    picture, context = sent
    if not _is_window_of(context, snapshot):
        return None

    spot = clickmark.mark_spot(pictures.last_click, picture.geometry, (picture.width, picture.height))
    if spot is None:
        return replace(picture, is_behind_a_menu=True) if _is_of_a_surface(picture.geometry) else None

    return replace(marked_copy(picture, spot), is_behind_a_menu=True)


def _is_of_a_surface(geometry: clickmark.PictureGeometry) -> bool:
    """Whether a picture is of one drawn surface, and not of the whole window."""
    return geometry.frame != geometry.window_frame


def _is_window_of(context: PictureContext | None, snapshot: Snapshot) -> bool:
    """Whether the read of an open menu is of the window a picture showed: of its page nothing answers meanwhile."""
    if snapshot.binding is None or context is None or context.binding.window != snapshot.binding.window:
        return False

    return (context.pid, context.bundle_id) == (snapshot.app.get("pid"), snapshot.app.get("bundle_id"))


def timing_ms(pictures: PictureRequest | None) -> list[float]:
    """The milliseconds of every picture a request has taken so far."""
    if pictures is None:
        return []

    return [take.total_ms for take in pictures.timings]
