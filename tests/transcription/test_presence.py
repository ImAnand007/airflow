from __future__ import annotations

import pytest

import transcription
from transcription import local, parakeet


@pytest.mark.parametrize(("pack", "source", "offline", "installed", "download"), [
    ("models/stt", "", "0", True, False),
    (None, "folder", "0", True, False),
    (None, "publisher/model", "0", False, True),
    (None, "publisher/model", "1", False, False),
])
def test_a_download_is_needed_only_when_nothing_is_here_and_the_network_is_allowed(
        pack: str | None, source: str, offline: str, installed: bool, download: bool, tmp_path: object,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", offline)
    monkeypatch.setattr(parakeet, "packed_folder", lambda bits: pack)
    monkeypatch.setattr(local, "resolve_model_source", lambda name: str(tmp_path) if source == "folder" else source)

    assert transcription.is_installed() is installed
    assert transcription.is_download_needed() is download


def test_another_speech_engine_is_not_looked_for() -> None:
    assert transcription.is_installed("per_language") and not transcription.is_download_needed("per_language")
