from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from transcription.moonshine import (
    MoonshineStream,
    _import_speech_dependencies,
    _load_earlybird,
    _load_moonshine,
)

ROOT = Path(__file__).resolve().parents[2]
INSTALL_COMMAND = "uv sync --locked --group full"


class MissingModuleImporter:
    def __init__(self, missing_name: str) -> None:
        self.missing_name = missing_name
        self.requested: list[str] = []

    def __call__(self, name: str) -> ModuleType:
        self.requested.append(name)
        if name == self.missing_name:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return ModuleType(name)


class RecordingImporter:
    def __init__(self) -> None:
        self.requested: list[str] = []

    def __call__(self, name: str) -> ModuleType:
        self.requested.append(name)
        return ModuleType(name)


def test_importing_moonshine_does_not_import_torch_or_the_earlybird_engine() -> None:
    check = (
        "import sys\n"
        "import transcription.moonshine\n"
        "imported = [name for name in ('torch', 'transformers', 'vendor.earlybird.earlybird')"
        " if name in sys.modules]\n"
        "assert not imported, imported\n"
    )

    result = subprocess.run([sys.executable, "-c", check], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_an_unknown_engine_is_rejected_before_loading_dependencies() -> None:
    with pytest.raises(ValueError, match="unknown per-language STT engine"):
        MoonshineStream("es", "unknown", "model")


def test_speech_dependencies_are_imported_torch_transformers_then_earlybird() -> None:
    importer = RecordingImporter()

    dependencies = _import_speech_dependencies(importer)

    assert importer.requested == ["torch", "transformers", "vendor.earlybird.earlybird"]
    assert [module.__name__ for module in dependencies] == importer.requested


@pytest.mark.parametrize("missing_name", ["torch", "transformers", "vendor.earlybird.earlybird"])
def test_a_missing_speech_dependency_names_it_and_how_to_install_it(missing_name: str) -> None:
    importer = MissingModuleImporter(missing_name)

    with pytest.raises(ImportError) as raised:
        _import_speech_dependencies(importer)

    assert type(raised.value) is ImportError
    assert missing_name in str(raised.value)
    assert INSTALL_COMMAND in str(raised.value)


def test_loading_the_earlybird_engine_without_torch_says_how_to_install_it() -> None:
    with pytest.raises(ImportError, match="torch") as raised:
        _load_earlybird("model", 1, MissingModuleImporter("torch"))

    assert INSTALL_COMMAND in str(raised.value)


def test_loading_the_moonshine_stream_engine_without_transformers_says_how_to_install_it() -> None:
    with pytest.raises(ImportError, match="transformers") as raised:
        _load_moonshine("model", 1, MissingModuleImporter("transformers"))

    assert INSTALL_COMMAND in str(raised.value)
