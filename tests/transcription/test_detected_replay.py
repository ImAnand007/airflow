from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from runtime.capacity import Settings
from transcription import second, whisper
from transcription.whisper_window import verified

LARGE = Settings(second_hearing=True, whole_sentence_models=True)
AUDIO = [np.zeros(16000, dtype=np.float32)]


def _understood(text: str, language: str) -> bool:
    return text == "Ouvrir Atlas" and language == "fr"


def _unavailable(code: str) -> None:
    raise FileNotFoundError(code)


def test_auto_reuses_one_multilingual_fallback_after_the_specialists() -> None:
    calls = []

    def identify(chunks: list) -> tuple[str, str]:
        calls.append(len(chunks))
        return "Ouvrir Atlas", "fr"

    opinion = second.SecondOpinion(_understood, ["en", "es"], load=_unavailable, identify=identify)
    assert opinion.better(AUDIO, "?", "en") == ("Ouvrir Atlas", "fr")
    assert calls == [1]
    assert opinion.better(AUDIO, "Ouvrir Atlas", "fr") is None
    assert calls == [1]


@pytest.mark.parametrize("identified", [("Ouvrir Atlas", "unknown"), ("", "fr"), ("?", "fr"), None])
def test_unusable_replays_preserve_the_original(identified: tuple[str, str] | None) -> None:
    opinion = second.SecondOpinion(_understood, ["en"], load=_unavailable, identify=lambda chunks: identified)
    assert opinion.better(AUDIO, "?", "es") is None


def test_multilingual_replay_stays_off_for_fixed_languages_and_restricted_memory() -> None:
    assert second.from_config(_understood, True, LARGE, {}, language="auto")._identify is not None
    assert second.from_config(_understood, True, LARGE, {}, language="es")._identify is None
    assert second.from_config(_understood, True, Settings(), {})._identify is None


def test_detected_replay_uses_audio_language_and_obeys_memory_limits() -> None:
    def decode(audio: np.ndarray, **options: object) -> dict:
        assert audio.size == 16000 and options["language"] is None
        return {"text": " Ouvrir Atlas ", "language": "fr"}

    assert whisper.identify(AUDIO, run=decode, policy=LARGE) == ("Ouvrir Atlas", "fr")
    assert whisper.identify(AUDIO, run=decode, policy=Settings()) is None
    assert whisper.identify([AUDIO[0][:100]], run=decode, policy=LARGE) is None


def test_detected_failure_does_not_disclose_the_transcript(capsys: pytest.CaptureFixture[str]) -> None:
    def identify(chunks: list) -> None:
        raise ValueError("private speech")

    opinion = second.SecondOpinion(_understood, ["en"], load=_unavailable, identify=identify)
    assert opinion.better(AUDIO, "?", "en") is None
    assert "private speech" not in capsys.readouterr().err


def _decoded(**changes: object) -> SimpleNamespace:
    fields = dict(text="Ouvrir Atlas", language="fr", avg_logprob=-0.4, no_speech_prob=0.02,
                  compression_ratio=0.7, tokens=[1, 2, 3])
    return SimpleNamespace(**(fields | changes))


def test_verified_window_keeps_language_and_text_from_the_same_decoding() -> None:
    assert verified(_decoded(), 4) == {"text": "Ouvrir Atlas", "language": "fr"}


@pytest.mark.parametrize("changes", [
    {"tokens": []}, {"tokens": [1, 2, 3, 4]}, {"no_speech_prob": 0.9},
    {"compression_ratio": 2.9}, {"avg_logprob": -1.2}, {"avg_logprob": float("nan")},
])
def test_ambiguous_or_incomplete_windows_do_not_replace_speech(changes: dict[str, object]) -> None:
    assert verified(_decoded(**changes), 4) == {}
