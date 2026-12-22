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
    """The picture an open menu was asked on, sent already in this task, with the place of the menu marked.

    No picture is taken while a menu is open, so without this one the planner cannot tell what the menu is of.
    """
    click = pictures.last_click if pictures is not None and snapshot.context_menu else None
    if click is None or click.asked_on is None or not pictures.screen.is_enabled():
        return None
    if not _is_window_of(click.context, snapshot):
        return None

    picture = click.asked_on
    spot = clickmark.mark_spot(click, click.geometry, (picture.width, picture.height))

    return replace(marked_copy(picture, spot), is_behind_a_menu=True) if spot is not None else None


def _is_window_of(context: PictureContext, snapshot: Snapshot) -> bool:
    """Whether the read of an open menu is of the window a picture showed: of its page nothing answers meanwhile."""
    if snapshot.binding is None or context.binding.window != snapshot.binding.window:
        return False

    return (context.pid, context.bundle_id) == (snapshot.app.get("pid"), snapshot.app.get("bundle_id"))


def timing_ms(pictures: PictureRequest | None) -> list[float]:
    """The milliseconds of every picture a request has taken so far."""
    if pictures is None:
        return []

    return [take.total_ms for take in pictures.timings]
