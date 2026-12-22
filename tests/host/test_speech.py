from __future__ import annotations

import numpy as np

from runtime.host.speech import MAXIMUM_QUEUED_SECONDS, MacAudioOut, voice_languages


class FakeStream:
    def __init__(self, rate: int, fill) -> None:
        self.rate = rate
        self.fill = fill
        self.is_started = False
        self.is_stopped = False
        self.is_closed = False

    @property
    def active(self) -> bool:
        return self.is_started and not self.is_stopped

    def start(self) -> None:
        self.is_started = True

    def stop(self) -> None:
        self.is_stopped = True

    def close(self) -> None:
        self.is_closed = True


class FakeStreamFactory:
    def __init__(self) -> None:
        self.streams: list[FakeStream] = []

    def __call__(self, rate: int, fill) -> FakeStream:
        stream = FakeStream(rate, fill)
        self.streams.append(stream)
        return stream


def _pcm(*samples: int) -> bytes:
    return np.array(samples, dtype=np.int16).tobytes()


def test_mac_audio_out_plays_the_queued_pcm_through_the_stream() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(_pcm(1, 2, 3, 4), 24000)
    outdata = np.zeros(4, dtype=np.int16)
    factory.streams[0].fill(outdata)

    assert factory.streams[0].rate == 24000
    assert list(outdata) == [1, 2, 3, 4]


def test_mac_audio_out_leaves_the_unfilled_tail_silent() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(_pcm(5, 6), 16000)
    outdata = np.full(4, 9, dtype=np.int16)
    factory.streams[0].fill(outdata)

    assert list(outdata) == [5, 6, 0, 0]


def test_mac_audio_out_keeps_the_samples_the_callback_could_not_take() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(_pcm(1, 2, 3, 4), 16000)
    first = np.zeros(2, dtype=np.int16)
    second = np.zeros(2, dtype=np.int16)
    factory.streams[0].fill(first)
    factory.streams[0].fill(second)

    assert list(first) == [1, 2]
    assert list(second) == [3, 4]


def test_mac_audio_out_stop_drops_the_queue_and_closes_the_stream() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(_pcm(1, 2, 3, 4), 16000)
    audio.stop()
    outdata = np.full(4, 7, dtype=np.int16)
    factory.streams[0].fill(outdata)

    assert list(outdata) == [0, 0, 0, 0]
    assert factory.streams[0].is_stopped and factory.streams[0].is_closed


def test_mac_audio_out_keeps_only_a_small_amount_of_audio_queued() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)
    rate = 1000
    budget = int(MAXIMUM_QUEUED_SECONDS * rate)

    audio.play(np.ones(budget, dtype=np.int16).tobytes(), rate)
    audio.play(np.full(budget, 5, dtype=np.int16).tobytes(), rate)
    outdata = np.zeros(budget, dtype=np.int16)
    factory.streams[0].fill(outdata)

    assert set(outdata.tolist()) == {5}


def test_mac_audio_out_plays_a_long_reply_whole_when_it_arrives_faster_than_it_plays() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)
    rate = 1000
    seconds = 30

    for second in range(seconds):
        audio.play(np.full(rate, second + 1, dtype=np.int16).tobytes(), rate)
    outdata = np.zeros(seconds * rate, dtype=np.int16)
    factory.streams[0].fill(outdata)

    assert outdata[::rate].tolist() == list(range(1, seconds + 1))


def test_mac_audio_out_opens_a_new_stream_when_the_rate_changes() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(_pcm(1, 2), 24000)
    audio.play(_pcm(3, 4), 16000)

    assert [stream.rate for stream in factory.streams] == [24000, 16000]
    assert factory.streams[0].is_closed and factory.streams[1].is_started


def test_mac_audio_out_opens_no_stream_for_an_empty_payload() -> None:
    factory = FakeStreamFactory()
    audio = MacAudioOut(stream_factory=factory)

    audio.play(b"", 24000)

    assert factory.streams == []


class FakeVoice:
    def __init__(self, language: str) -> None:
        self._language = language

    def language(self) -> str:
        return self._language


def test_each_platform_voice_is_read_through_its_language_method() -> None:
    voices = [FakeVoice("en-US"), FakeVoice("es-AR"), FakeVoice("en-US")]

    assert voice_languages(voices) == ["en-US", "es-AR"]
