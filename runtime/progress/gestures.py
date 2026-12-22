from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..actions import Action
from ..pictureencoding import Picture
from ..picturepreview import MAX_SAMPLE_SIZE, SAMPLE_SCALE
from ..snapshot import Snapshot
from ..surface import SURFACE_KIND
from .traces import FAINT_CHANGE, Gesture

if TYPE_CHECKING:
    from PIL import Image

CARET_CELLS = 2     # the widest a blinking caret shows, on the edge of two cells


@dataclass(frozen=True)
class Surface:
    identifier: int
    handle: object = field(repr=False)
    document: object = field(repr=False)
    frame: tuple[float, ...]
    size: tuple[int, int]

    def gesture(self, action: Action) -> Gesture | None:
        """Locate an explicit click or drop in the picture used to choose the action."""
        if not action.start or action.target != self.identifier:
            return None

        return Gesture(action.start, action.end or action.start)

    def matches(self, other: Surface) -> bool:
        """Require the same surface and coordinate system despite transient ID changes."""
        return (self.handle == other.handle and self.document == other.document
                and self.frame == other.frame and self.size == other.size)


def surface(snapshot: Snapshot, picture: Picture) -> Surface | None:
    """Bind a sample to the exact pictured canvas or window."""
    element = snapshot.get(picture.element_id)
    if not element or element.kind != SURFACE_KIND or not element.frame or element.offscreen or element.secure:
        return None

    size = picture.width, picture.height
    if min(size) <= 0 or tuple(round(value) for value in element.frame[2:]) != size:
        return None

    binding = snapshot.binding
    document = (binding.page, hash(binding.url)) if binding else None
    return Surface(element.id, element.handle, document, tuple(element.frame), size)


@dataclass(frozen=True)
class Sample:
    surface: Surface
    size: tuple[int, int]
    extent: tuple[int, int]
    pixels: bytes = field(repr=False)

    def changed(self, after: Sample, gesture: Gesture) -> bool:
        """Compare the gesture only across matching coordinate systems."""
        if self.size != after.size or self.extent != after.extent or not self.surface.matches(after.surface):
            return False

        return gesture.changed(self.pixels, after.pixels, self.size, self.extent)

    def differs(self, after: Sample) -> bool:
        """Whether the two samples of one surface show something different in any place."""
        from PIL import Image, ImageChops

        if self.size != after.size or not self.surface.matches(after.surface):
            return False
        shown = (Image.frombytes("RGB", self.size, pixels) for pixels in (self.pixels, after.pixels))
        changed = ImageChops.difference(*shown).convert("L").point(lambda level: level > FAINT_CHANGE and 255).getbbox()

        return changed is not None and changed[2] - changed[0] > CARET_CELLS and changed[3] - changed[1] > 1


def sample(image: Image.Image, shown: Surface) -> Sample:
    """Reduce an already permitted picture for the next local observation only."""
    from PIL import Image

    width, height = shown.size
    target = tuple(max(1, min(limit, side // SAMPLE_SCALE)) for limit, side in zip(MAX_SAMPLE_SIZE, (width, height)))
    image.draft("RGB", target)
    if image.size != target:
        image = image.resize(target, Image.Resampling.BOX)
    if image.mode != "RGB":
        image = image.convert("RGB")

    return Sample(shown, image.size, shown.size, image.tobytes())
