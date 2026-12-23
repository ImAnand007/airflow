from __future__ import annotations

from pathlib import Path

import pytest

from tests.files.disk import FakeTrash


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A person's folder of its own, with two files and two folders."""
    folder = tmp_path.resolve() / "ana"
    for name in ("Documents", "Downloads"):
        (folder / name).mkdir(parents=True)
    (folder / "Downloads" / "scan.pdf").write_text("a scan")
    (folder / "Downloads" / "notes.txt").write_text("some notes")
    monkeypatch.setenv("HOME", str(folder))

    return folder


@pytest.fixture
def disk(home: Path) -> FakeTrash:
    """The disk of that folder."""
    return FakeTrash(home)
