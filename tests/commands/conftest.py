from __future__ import annotations

import pytest


@pytest.fixture
def background_off(monkeypatch):
    """A case about the command flow, not about working in a window that is not in front."""
    from runtime import target as command_target
    monkeypatch.setattr(command_target, "is_enabled", lambda: False)
