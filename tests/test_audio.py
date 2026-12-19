"""The microphone's loudness as the number the client's aura follows: never the audio."""
from __future__ import annotations

import time

import numpy as np
import soundfile

from runtime.audio import SR, FileSource, LevelMeter, capture_time, stamped, stream_origin, unstamped


def test_silence_is_zero_and_a_loud_chunk_is_one():
    meter = LevelMeter(floor=0.004, ceiling=0.2)

    assert meter.level(np.zeros(1280, dtype=np.float32)) == 0.0
    assert meter.level(np.full(1280, 0.4, dtype=np.float32)) == 1.0


def test_a_level_between_the_floor_and_the_ceiling_is_proportional():
    meter = LevelMeter(floor=0.0, ceiling=0.5)

    level = meter.level(np.full(1280, 0.25, dtype=np.float32))

    assert 0.49 < level < 0.51


def test_audio_the_runtime_cannot_measure_is_quiet_not_an_error():
    assert LevelMeter().level(b"not audio") == 0.0


def test_the_floor_and_the_ceiling_come_from_the_speech_data():
    from runtime.live import _level_meter
    from runtime.audio import LevelMeter

    meter = _level_meter(LevelMeter)

    assert meter.floor < meter.ceiling


def test_a_chunk_with_no_capture_time_says_none():
    assert capture_time(np.zeros(1280, dtype=np.float32)) is None


def test_a_stream_starts_when_its_first_chunk_began_to_be_captured():
    chunks = [stamped(np.zeros(1280, dtype=np.float32), at) for at in (10.08, 10.16, 10.24)]

    assert stream_origin(capture_time(chunks[-1]), chunks) == 10.0
    assert stream_origin(None, chunks) is None


def test_a_file_played_at_real_time_stamps_each_chunk_when_its_audio_ends(tmp_path):
    path = tmp_path / "three.wav"
    soundfile.write(path, np.zeros(3 * 1280, dtype=np.float32), SR)
    started = time.monotonic()

    with FileSource(str(path), tail_s=0.0) as source:
        stamps = [capture_time(chunk) for chunk in source]

    assert [round(later - earlier, 3) for earlier, later in zip(stamps, stamps[1:])] == [0.08, 0.08]
    assert started + 0.08 <= stamps[0] and stamps[-1] <= time.monotonic()


def test_a_stamped_chunk_reaches_the_speech_model_as_a_plain_array_of_the_same_samples():
    samples = np.arange(4, dtype=np.float32)

    plain = unstamped(stamped(samples, 3.0))

    assert type(plain) is np.ndarray and capture_time(plain) is None
    assert np.array_equal(plain, samples)
