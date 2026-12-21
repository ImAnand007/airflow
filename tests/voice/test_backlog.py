from __future__ import annotations

import time
from collections.abc import Iterator

from runtime.audio import CHUNK, SR, CapturedChunk, stamped
from runtime.holdcapture import mark_ownership
from runtime.listening import listen
from tests.transcription.test_stt_parakeet import ScreenBackend, ramp
from tests.voice.test_held_epoch import FakeLive, HeldActivation, ScriptEndpointer
from transcription.parakeet_stream import _ScreenStream


class CommandDecoder(ScreenBackend):
    def __init__(self, window_seconds: int = 20) -> None:
        super().__init__()
        self.hop = CHUNK * 2
        self.max_samples = window_seconds * SR

    def stream(self) -> _ScreenStream:
        return _ScreenStream(self)


def queued_chunks(recent_chunks: int) -> Iterator[CapturedChunk]:
    count = 25
    for index in range(count):
        captured_at = time.monotonic() - (0.0 if index >= count - recent_chunks else 2.0)
        audio = stamped(ramp(index * CHUNK, CHUNK), captured_at)
        yield mark_ownership(audio, 1, index < count - 1)


def hear_buffered(decoder: CommandDecoder, *, recent_chunks: int = 0, pre_roll: int = 0) -> tuple[str, list[str]]:
    partials: list[str] = []
    reports = list(listen(queued_chunks(recent_chunks), decoder, FakeLive(), "es",
                          once=True, activation=HeldActivation(),
                          endpointer_factory=lambda: ScriptEndpointer([None] * pre_roll + ["start"]),
                          on_partial=lambda update: partials.append(update.text)))
    return reports[0].transcript, partials


def test_queued_speech_decodes_once_at_release_without_replaying_old_partials() -> None:
    decoder = CommandDecoder()
    result, partials = hear_buffered(decoder)

    assert result == "w0 w1 w2 w3 w4 w5 w6 w7"
    assert decoder.calls == 1
    assert partials == []


def test_partials_resume_when_the_listener_catches_up() -> None:
    decoder = CommandDecoder()
    result, partials = hear_buffered(decoder, recent_chunks=4)

    assert result == "w0 w1 w2 w3 w4 w5 w6 w7"
    assert len(partials) == 2
    assert partials[0].startswith("w0 w1 w2 w3 w4 w5 w6")


def test_queued_pre_roll_is_included_without_decoding_a_discarded_preview() -> None:
    decoder = CommandDecoder()
    result, partials = hear_buffered(decoder, pre_roll=4)

    assert result == "w0 w1 w2 w3 w4 w5 w6 w7"
    assert decoder.calls == 1
    assert partials == []


def test_deferred_audio_still_commits_words_before_the_window_rolls() -> None:
    decoder = CommandDecoder(window_seconds=1)
    decoder.block = CHUNK
    decoder.max_samples = CHUNK * 12
    result, partials = hear_buffered(decoder)

    assert result.split() == [f"w{index}" for index in range(25)]
    assert partials == []
