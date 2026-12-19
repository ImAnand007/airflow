from __future__ import annotations

import gc
import threading
import weakref
from types import SimpleNamespace

import numpy as np
import pytest

from runtime.audio import CHUNK, SR
from runtime.listening import listen
from runtime.phase import LongPhase
from runtime.replay_audio import MAXIMUM_REPLAY_CHUNKS, MAXIMUM_REPLAY_SAMPLES, ReplayAudio
from tests.support.live_audio import Script


class FakePointing:
    def begin(self, origin: object) -> None:
        pass

    def hear(self, update: object) -> None:
        pass

    def end(self) -> None:
        pass


class FakeLive:
    def __init__(self) -> None:
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.ex = SimpleNamespace(stop=threading.Event())
        self.long_running = LongPhase()
        self.fired, self.submitted, self.cancelled = False, 0, 0
        self.finished: list[str] = []

    def start(self) -> None:
        pass

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled += 1

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> SimpleNamespace:
        self.finished.append(command)
        return SimpleNamespace(transcript=command, error="")


class FakeMeasurement:
    def __init__(self) -> None:
        self.events: list[object] = []

    def model(self, event: object) -> None:
        self.events.append(event)


class CountingStream:
    def __init__(self, final: str) -> None:
        self.final = final
        self.fed_lengths: list[int] = []

    def feed(self, chunk: object) -> list:
        self.fed_lengths.append(len(chunk))
        return []

    def finish(self) -> SimpleNamespace:
        return SimpleNamespace(text=self.final, lang="es", words=[])


class CountingBackend:
    name = "fake"

    def __init__(self, final: str = "abrí notas") -> None:
        self.final = final
        self.streams: list[CountingStream] = []

    def stream(self) -> CountingStream:
        stream = CountingStream(self.final)
        self.streams.append(stream)
        return stream


class RecordingSecond:
    def __init__(self, answer: tuple[str, str] | None = None) -> None:
        self.answer = answer
        self.calls: list[tuple[int, int, str]] = []

    def better(self, chunks: list, text: str, lang: str) -> tuple[str, str] | None:
        self.calls.append((len(chunks), sum(len(chunk) for chunk in chunks), lang))
        return self.answer


class WeakSecond:
    def __init__(self) -> None:
        self.refs: list[weakref.ReferenceType] = []

    def better(self, chunks: list, text: str, lang: str) -> None:
        self.refs.extend(weakref.ref(chunk) for chunk in chunks)
        return None


class WeakChunk:
    def __len__(self) -> int:
        return CHUNK


def test_replay_audio_does_not_retain_chunks_when_disabled_but_counts_samples() -> None:
    replay = ReplayAudio(False)

    replay.begin([b"ab"])
    replay.append(b"cde")

    assert replay.samples == 5
    assert replay.chunks == []
    assert not replay.is_available


def test_replay_audio_keeps_pre_roll_and_chunks_in_order_when_enabled() -> None:
    replay = ReplayAudio(True)

    replay.begin([b"a", b"bb"])
    replay.append(b"ccc")

    assert replay.samples == 6
    assert replay.chunks == [b"a", b"bb", b"ccc"]
    assert replay.is_available


def test_replay_audio_skips_empty_chunks_without_overflowing() -> None:
    replay = ReplayAudio(True)

    replay.begin([b""])
    for _ in range(MAXIMUM_REPLAY_CHUNKS + 1):
        replay.append(b"")

    assert replay.samples == 0
    assert replay.chunks == []
    assert replay.is_available


def test_replay_audio_keeps_exactly_sixty_seconds() -> None:
    chunk = bytes(MAXIMUM_REPLAY_SAMPLES // 60)
    replay = ReplayAudio(True)

    for _ in range(60):
        replay.append(chunk)

    assert replay.samples == MAXIMUM_REPLAY_SAMPLES
    assert len(replay.chunks) == 60
    assert replay.is_available


def test_replay_audio_discards_everything_on_the_first_sample_past_sixty_seconds() -> None:
    chunk = bytes(MAXIMUM_REPLAY_SAMPLES // 60)
    replay = ReplayAudio(True)

    for _ in range(60):
        replay.append(chunk)
    replay.append(b"x")

    assert replay.samples == MAXIMUM_REPLAY_SAMPLES + 1
    assert replay.chunks == []
    assert not replay.is_available


def test_replay_audio_discards_everything_when_the_chunk_limit_is_exceeded() -> None:
    replay = ReplayAudio(True)

    for _ in range(MAXIMUM_REPLAY_CHUNKS):
        replay.append(b"x")
    replay.append(b"x")

    assert replay.samples == MAXIMUM_REPLAY_CHUNKS + 1
    assert replay.chunks == []
    assert not replay.is_available


def test_replay_audio_starts_fresh_after_an_overflow() -> None:
    chunk = bytes(MAXIMUM_REPLAY_SAMPLES // 60)
    replay = ReplayAudio(True)

    for _ in range(61):
        replay.append(chunk)
    replay.begin([b"ab"])
    replay.append(b"cd")

    assert replay.samples == 4
    assert replay.chunks == [b"ab", b"cd"]
    assert replay.is_available


def test_replay_audio_release_drops_chunks_and_counters() -> None:
    replay = ReplayAudio(True)
    replay.begin([b"ab"])
    replay.append(b"c")

    replay.release()

    assert replay.samples == 0
    assert replay.chunks == []
    assert replay.is_available


def test_replay_audio_detaches_retained_array_slices_from_their_backing_array() -> None:
    backing = np.arange(SR * 4, dtype=np.float32)
    replay = ReplayAudio(True)

    replay.append(backing[:10])
    retained = replay.chunks[0]

    assert not np.shares_memory(retained, backing)
    assert np.array_equal(retained, backing[:10])


def test_listen_measures_audio_samples_incrementally_without_a_second_hearing() -> None:
    live, measurement = FakeLive(), FakeMeasurement()
    live.measurement = measurement
    chunks = [bytes(CHUNK)] * 3

    reports = list(listen(chunks, CountingBackend(), live, "es", once=True,
                          endpointer_factory=lambda: Script(["start", None, "end"])))

    assert len(reports) == 1
    assert live.finished == ["abrí notas"]
    assert measurement.events[0].audio_seconds == pytest.approx(3 * CHUNK / SR)


def test_listen_gives_the_whole_utterance_and_its_pre_roll_to_a_second_hearing() -> None:
    live, second = FakeLive(), RecordingSecond(("abrí notas", "es"))
    chunks = [bytes(CHUNK)] * 7
    events = [None, None, None, None, "start", None, "end"]

    reports = list(listen(chunks, CountingBackend("avris afari"), live, "es", second=second, once=True,
                          endpointer_factory=lambda: Script(events)))

    assert [report.transcript for report in reports] == ["abrí notas"]
    assert live.finished == ["abrí notas"]
    assert second.calls == [(7, 7 * CHUNK, "es")]


def test_listen_skips_second_hearing_when_replay_overflows() -> None:
    live, measurement, second = FakeLive(), FakeMeasurement(), RecordingSecond(("abrí notas", "es"))
    live.measurement = measurement
    chunks = [bytes(SR)] * 61
    events = ["start"] + [None] * 59 + ["end"]
    backend = CountingBackend("avris afari")

    reports = list(listen(chunks, backend, live, "es", second=second, once=True,
                          endpointer_factory=lambda: Script(events)))

    assert [report.transcript for report in reports] == ["avris afari"]
    assert live.finished == ["avris afari"]
    assert second.calls == []
    assert backend.streams[0].fed_lengths == [SR] * 61
    assert measurement.events[0].audio_seconds == pytest.approx(61.0)


def test_listen_replays_fresh_after_a_previous_utterance_overflowed() -> None:
    live, second = FakeLive(), RecordingSecond(("abrí notas", "es"))
    chunks = [bytes(SR)] * 61 + [b"abc"] * 3
    events = ["start"] + [None] * 59 + ["end", "start", None, "end"]

    reports = list(listen(chunks, CountingBackend("avris afari"), live, "es", second=second,
                          endpointer_factory=lambda: Script(events)))

    assert [report.transcript for report in reports] == ["avris afari", "abrí notas"]
    assert second.calls == [(3, 9, "es")]


@pytest.mark.parametrize("second_factory", [lambda: None, WeakSecond], ids=["no-second", "second"])
def test_listen_releases_utterance_audio_once_the_utterance_closes(second_factory) -> None:
    refs: list[weakref.ReferenceType] = []

    def source():
        for _ in range(3):
            chunk = WeakChunk()
            refs.append(weakref.ref(chunk))
            yield chunk

    listener = listen(source(), CountingBackend(), FakeLive(), "es", second=second_factory(), once=True,
                      endpointer_factory=lambda: Script(["start", None, "end"]))

    next(listener)
    gc.collect()

    assert refs[0]() is None and refs[1]() is None
    listener.close()
