from fnmatch import fnmatch
from pathlib import Path

import pytest

from transcription.local import build_hugging_face_lookup, cached_model, resolve_model_source


class CachedSnapshot:
    def __init__(self, folder: Path, missing: tuple[str, ...]) -> None:
        self.folder = folder
        self.missing = missing

    def __call__(self, name: str, /, *, local_files_only: bool, ignore_patterns: list[str]) -> str:
        assert local_files_only
        for filename in self.missing:
            if not any(fnmatch(filename, pattern) for pattern in ignore_patterns):
                raise FileNotFoundError(filename)
        return str(self.folder)


def test_repository_artwork_and_examples_do_not_block_offline_speech(tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "model.safetensors").write_bytes(b"weights")
    missing = ("README.md", ".gitattributes", "assets/results.png", "tests/audio/sample.wav")
    lookup = build_hugging_face_lookup(CachedSnapshot(tmp_path, missing))

    assert resolve_model_source("example/model", lookup, is_offline=True) == str(tmp_path)
    assert cached_model("example/model", lookup) == str(tmp_path)


@pytest.mark.parametrize("filename", ["config.json", "model.safetensors", "tokenizer.json", "assets/tokenizer.model"])
def test_missing_speech_inputs_still_block_offline_lookup(tmp_path: Path, filename: str) -> None:
    lookup = build_hugging_face_lookup(CachedSnapshot(tmp_path, (filename,)))

    with pytest.raises(FileNotFoundError):
        cached_model("example/model", lookup)
