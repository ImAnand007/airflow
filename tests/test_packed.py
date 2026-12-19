"""The project's own pack of the speech weights: what its marker says and when it is used.

No model is loaded: only the marker reading and the folder choice are exercised.
"""
from __future__ import annotations

from transcription import packed, parakeet


def test_a_folder_without_a_marker_is_not_a_pack(tmp_path):
    assert packed.read_marker(str(tmp_path)) is None


def test_a_marker_that_is_not_json_is_not_a_pack(tmp_path):
    (tmp_path / "packed.json").write_text("not json")
    assert packed.read_marker(str(tmp_path)) is None


def test_the_marker_says_what_the_pack_is(tmp_path):
    (tmp_path / "packed.json").write_text('{"bits": 8, "group_size": 64}')
    assert packed.read_marker(str(tmp_path)) == {"bits": 8, "group_size": 64}


def test_the_pack_is_used_only_at_the_bits_it_was_made_for(tmp_path, monkeypatch):
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "model.safetensors").write_bytes(b"weights")
    (tmp_path / "packed.json").write_text('{"bits": 8, "group_size": 64, "source": "parakeet-tdt-0.6b-v3"}')
    monkeypatch.setattr("runtime.models.path", lambda name: str(tmp_path) if name == "stt" else None)

    assert parakeet.packed_folder(8) == str(tmp_path)
    assert parakeet.packed_folder(4) is None          # packed at 8 bits, asked for 4
    assert parakeet.packed_folder(0) is None          # the published model was asked for


def test_without_a_pack_folder_the_published_model_is_used(monkeypatch):
    monkeypatch.setattr("runtime.models.path", lambda name: None)
    assert parakeet.packed_folder(8) is None
