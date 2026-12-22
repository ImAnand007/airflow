from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime.fast import config


@pytest.fixture(autouse=True)
def looking(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A picture goes with every turn, as shipped."""
    preferences.reset()
    monkeypatch.setenv("AIRFLOW_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    yield
    preferences.reset()
