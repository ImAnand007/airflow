from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..metrics import Event

if TYPE_CHECKING:
    from ..planner import Call


_SPEECH_NAMES = {
    "parakeet_redecode": "Parakeet",
    "cohere_redecode": "Cohere",
    "moonshine_stream": "Moonshine",
    "per_language_auto": "Moonshine",
}
_POINTER_NAMES = {
    "inclusionAI/UI-Venus-1.5-2B": "UI-Venus-1.5-2B",
    "Hcompany/Holo-3.1-0.8B": "Holo-3.1-0.8B",
}


def selector(call: Call | None) -> Event:
    """Use the actual context size, with the cached prefix counted only once."""
    if call is None:
        return Event(kind="model", provider="local", model="Selector", outcome="error")

    context = getattr(call, "tokens_without_cache", call.prompt_tokens)
    return Event(
        kind="model", provider="local", model="Qwen3-0.6B" if call.model.endswith("/selector") else "Selector",
        duration_ms=call.ms_total, first_ms=call.ms_first_token,
        input_tokens=context, output_tokens=call.completion_tokens, cached_tokens=context - call.prompt_tokens,
    )


@dataclass(frozen=True)
class PointerCall:
    name: str
    started: float
    input_tokens: int

    def event(self, generated: int | None) -> Event:
        """Keep only inference dimensions, never image data or generated coordinates."""
        return Event(
            kind="model", provider="local", model=_POINTER_NAMES.get(self.name, "Pointer"),
            duration_ms=(time.perf_counter() - self.started) * 1000,
            input_tokens=self.input_tokens, output_tokens=generated,
            outcome="ok" if generated is not None else "error",
        )


class SpeechTiming:
    def __init__(self, backend_name: str) -> None:
        self._model = _SPEECH_NAMES.get(backend_name, "Speech")
        self._seconds = 0.0

    def __enter__(self) -> None:
        self._started = time.perf_counter()

    def __exit__(self, *_: object) -> None:
        self._seconds += time.perf_counter() - self._started

    def event(self, audio_seconds: float, failed: bool) -> Event:
        """Report one stream's total decode time and unique audio duration."""
        return Event(
            kind="speech", provider="local", model=self._model,
            duration_ms=self._seconds * 1000, audio_seconds=audio_seconds,
            outcome="error" if failed else "ok",
        )
