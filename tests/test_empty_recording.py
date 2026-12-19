from __future__ import annotations

import wave
from pathlib import Path

import pytest

from runtime.audio import CHUNK, FileSource


def write_empty_recording(path: Path, sample_rate: int) -> None:
    with wave.open(str(path), "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(sample_rate)
        recording.writeframes(b"")


@pytest.mark.parametrize("sample_rate", [8000, 16000, 44100, 48000])
def test_an_empty_recording_at_any_sample_rate_yields_no_chunks_without_tail(tmp_path, sample_rate):
    path = tmp_path / "empty.wav"
    write_empty_recording(path, sample_rate)

    with FileSource(str(path), realtime=False, tail_s=0.0) as source:
        assert source.speech_s == 0.0
        assert list(source) == []


def test_an_empty_recording_at_a_non_native_rate_plays_only_tail_silence(tmp_path):
    path = tmp_path / "empty.wav"
    write_empty_recording(path, 44100)

    with FileSource(str(path), realtime=False, tail_s=0.2) as source:
        chunks = list(source)

    assert len(source.x) == 3200
    assert [len(chunk) for chunk in chunks] == [CHUNK, CHUNK]
    assert all(len(chunk) == CHUNK and not chunk.any() for chunk in chunks)


@pytest.mark.parametrize(
    "contents",
    [b"", b"not a wav file", b"RIFF\x24\x00\x00\x00WAVEfmt "],
)
def test_malformed_or_header_truncated_recordings_are_rejected(tmp_path, contents):
    path = tmp_path / "broken.wav"
    path.write_bytes(contents)

    with pytest.raises(RuntimeError):
        FileSource(str(path), realtime=False)
