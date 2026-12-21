from __future__ import annotations

from collections.abc import Callable, Sequence

from . import wire


class OverlayBridge:
    """The Overlay interface over wire records; what the core draws over the screen goes to the client.

    `state`, `transcript`, `answer` and `confirm` are the service's own event stream and the
    confirmer's, so they are not repeated here; only the drawing primitives are overlay records.
    """

    has_virtual_cursor = True

    def __init__(self, send: Callable[[object], bool | None]) -> None:
        self._send = send

    def start(self) -> bool:
        return True

    def state(self, value: str) -> None:
        pass

    def transcript(self, text: str, lang: str = "") -> None:
        pass

    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> None:
        try:
            self._send(wire.Overlay("ring", frame=tuple(float(x) for x in frame), label=label, ms=float(ms)))
        except (TypeError, ValueError):
            return None

    def draw(self, shape: str, frame: Sequence[float], text: str = "", ms: float | None = None) -> None:
        try:
            self._send(wire.Overlay("draw", shape=shape, frame=tuple(float(x) for x in frame), label=text,
                                    ms=None if ms is None else float(ms)))
        except (TypeError, ValueError):
            return None

    def note(self, text: str, frame: Sequence[float] | None = None, ms: float | None = None) -> None:
        try:
            self._send(wire.Overlay("note", text=text,
                                    frame=None if frame is None else tuple(float(x) for x in frame),
                                    ms=None if ms is None else float(ms)))
        except (TypeError, ValueError):
            return None

    def erase(self) -> None:
        self.clear()

    def clear(self) -> None:
        self._send(wire.Overlay("clear"))

    def confirm(self, question: str, seconds: float) -> None:
        pass

    def answer(self, text: str, seconds: float = 8.0) -> None:
        pass

    def stop(self) -> None:
        pass
