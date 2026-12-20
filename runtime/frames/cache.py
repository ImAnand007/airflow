from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from .schema import Frame, FrameKey

MAXIMUM_FRAMES = 8


class FrameCache:
    def __init__(self, capacity: int = MAXIMUM_FRAMES) -> None:
        if capacity < 1:
            raise ValueError("the frame cache holds at least one frame")
        self._capacity = capacity
        self._frames: OrderedDict[FrameKey, Frame] = OrderedDict()
        self._lock = Lock()

    def get(self, key: FrameKey) -> Frame | None:
        """The frame held for this window and content, if it is still held."""
        with self._lock:
            frame = self._frames.get(key)
            if frame is not None:
                self._frames.move_to_end(key)
            return frame

    def put(self, key: FrameKey, frame: Frame) -> None:
        """Hold a frame for this window and content, dropping the least recently used."""
        with self._lock:
            self._frames[key] = frame
            self._frames.move_to_end(key)
            while len(self._frames) > self._capacity:
                self._frames.popitem(last=False)
