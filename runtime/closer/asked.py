from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..perception.schema import Region
from . import telling
from .piece import cut
from .region import asked_by

if TYPE_CHECKING:
    from PIL import Image

    from ..actions import Action
    from ..picturebudget import PictureContext
    from ..pictureencoding import Picture
    from ..picturescreen import Captured
    from ..snapshot import Element, Snapshot


@dataclass(frozen=True)
class Asked:
    region: Region
    context: PictureContext

    @classmethod
    def of(cls, action: Action, snapshot: Snapshot, picture: Picture | None) -> Asked | None:
        """What a look asks to see larger, bound to the window it is of; None for a look that names no part."""
        from ..picturebudget import take_context

        region, context = asked_by(action, snapshot, picture), take_context(snapshot)

        return cls(region, context) if region is not None and context is not None else None

    def added_to(self, picture: Picture, captured: Captured, shown: Element, context: PictureContext) -> Picture:
        """The picture with the part that was asked for, cut from the same capture and only for the same window."""
        piece = cut(captured.image, captured.frame, shown, self.region) if self._is_of(context) else None

        return replace(picture, closer=piece, closer_note=telling.note(piece))

    def _is_of(self, context: PictureContext) -> bool:
        asked_on = self.context

        return ((asked_on.pid, asked_on.bundle_id, asked_on.binding.window)
                == (context.pid, context.bundle_id, context.binding.window))


def under(picture: Picture, strip: Image.Image | None) -> Image.Image | None:
    """What goes under a picture: its enlarged part and then the strip of earlier pieces, or None for neither."""
    from ..pictureencoding import with_strip

    if picture.closer is None:
        return strip

    return picture.closer.image if strip is None else with_strip(picture.closer.image, strip)


def without(picture: Picture) -> Picture:
    """The picture as it is without the part that was asked for once."""
    return replace(picture, closer=None, closer_note="") if picture.closer_note else picture
