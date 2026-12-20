from __future__ import annotations

from dataclasses import dataclass

Point = tuple[float, float]
PixelBox = tuple[int, int, int, int]


@dataclass(frozen=True)
class FramePolicy:
    longest_edge_in_pixels: int
    jpeg_quality: int
    change_threshold: float
    heartbeat_in_seconds: float


@dataclass(frozen=True)
class Frame:
    jpeg: bytes
    width: int
    height: int
    scale: float
    signature: str
    captured_at: float

    def window_point(self, picture_point: Point) -> Point:
        """The window point a point on the picture names, one captured pixel a point."""
        return (picture_point[0] / self.scale, picture_point[1] / self.scale)

    def picture_point(self, window_point: Point) -> Point:
        """The point on the picture that a window point falls on."""
        return (window_point[0] * self.scale, window_point[1] * self.scale)


@dataclass(frozen=True)
class Thumbnail:
    pixels: bytes
    size: tuple[int, int]
    scale: float
    signature: str
    captured_at: float

    def source_box(self, box: PixelBox) -> PixelBox:
        """The box in captured image pixels that a box on the thumbnail covers."""
        return (round(box[0] / self.scale), round(box[1] / self.scale),
                round(box[2] / self.scale), round(box[3] / self.scale))


@dataclass(frozen=True)
class FrameKey:
    process_id: int
    window_number: int
    signature: str
