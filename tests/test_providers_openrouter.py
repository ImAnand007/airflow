from __future__ import annotations

import pytest

from runtime.planner import BrainError
from runtime.providers.openrouter import OpenRouterProvider


def test_a_stored_key_makes_the_provider_usable():
    assert OpenRouterProvider(stored=lambda name: name == "OPENROUTER_API_KEY").usable() is True
    assert OpenRouterProvider(stored=lambda name: False).usable() is False


def test_the_brain_is_what_the_build_returns():
    brain = OpenRouterProvider(stored=lambda name: True, build=lambda: "the brain").brain()

    assert brain == "the brain"


def test_a_missing_key_is_a_clear_error():
    def boom():
        raise BrainError("OPENROUTER_API_KEY is not set")
    with pytest.raises(BrainError) as raised:
        OpenRouterProvider(stored=lambda name: False, build=boom).brain()

    assert "OPENROUTER_API_KEY is not set" in str(raised.value)


def test_warm_starts_nothing():
    assert OpenRouterProvider(stored=lambda name: True).warm() is None
