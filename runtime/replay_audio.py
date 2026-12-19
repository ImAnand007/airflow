from __future__ import annotations

from collections.abc import Iterable, Sized

from .audio import SR

MAXIMUM_REPLAY_SECONDS = 60
MAXIMUM_REPLAY_SAMPLES = MAXIMUM_REPLAY_SECONDS * SR
MAXIMUM_REPLAY_CHUNKS = 4096


def _copy_chunk(chunk: Sized) -> Sized:
    if isinstance(chunk, memoryview):
        return chunk.tobytes()

    copy = getattr(chunk, "copy", None)
    return copy() if callable(copy) else chunk


class ReplayAudio:
    def __init__(self, is_enabled: bool) -> None:
        self._is_enabled = is_enabled
        self._chunks: list[Sized] = []
        self._samples = 0
        self._has_overflowed = False

    @property
    def samples(self) -> int:
        """Total samples heard in the current utterance, including discarded ones."""
        return self._samples

    @property
    def is_available(self) -> bool:
        """Whether the whole utterance can still be replayed for a second hearing."""
        return self._is_enabled and not self._has_overflowed

    @property
    def chunks(self) -> list[Sized]:
        """Copies of the retained chunks in arrival order."""
        return list(self._chunks)

    def begin(self, pre_roll: Iterable[Sized]) -> None:
        """Start a fresh utterance with the chunks kept before speech was detected."""
        self.release()
        for chunk in pre_roll:
            self.append(chunk)

    def append(self, chunk: Sized) -> None:
        """Count one heard chunk and retain it while the replay stays within limits."""
        size = len(chunk)
        self._samples += size

        if not self._is_enabled or self._has_overflowed or size == 0:
            return
        if self._exceeds_limits():
            self._discard()
            return

        self._chunks.append(_copy_chunk(chunk))

    def release(self) -> None:
        """Drop every retained chunk and reset the utterance counters."""
        self._chunks.clear()
        self._samples = 0
        self._has_overflowed = False

    def _exceeds_limits(self) -> bool:
        return (self._samples > MAXIMUM_REPLAY_SAMPLES
                or len(self._chunks) >= MAXIMUM_REPLAY_CHUNKS)

    def _discard(self) -> None:
        self._chunks.clear()
        self._has_overflowed = True
