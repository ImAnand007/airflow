from __future__ import annotations

from dataclasses import dataclass

from ..frames.schema import Thumbnail

Region = tuple[float, float, float, float]


@dataclass(frozen=True)
class View:
    number: int
    frame: Region
    thumbnail: Thumbnail
