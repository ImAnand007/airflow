from dataclasses import FrozenInstanceError, fields

import pytest

from runtime.metrics import Event


def test_event_defaults_match_the_contract():
    event = Event(kind="command", provider="rules")

    assert [field.name for field in fields(Event)] == [
        "kind",
        "provider",
        "model",
        "duration_ms",
        "first_ms",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
        "cost_usd",
        "images",
        "actions",
        "audio_seconds",
        "outcome",
        "first_line_ms",
    ]
    assert event.model == ""
    assert event.duration_ms is None
    assert event.first_ms is None
    assert event.input_tokens is None
    assert event.output_tokens is None
    assert event.cached_tokens is None
    assert event.reasoning_tokens is None
    assert event.cost_usd is None
    assert event.images == 0
    assert event.actions == 0
    assert event.audio_seconds is None
    assert event.outcome == "ok"


def test_event_is_frozen():
    event = Event(kind="command", provider="rules")

    with pytest.raises(FrozenInstanceError):
        event.actions = 2


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "other", "provider": "rules"},
        {"kind": "command", "provider": "openrouter"},
        {"kind": "model", "provider": "rules"},
        {"kind": "speech", "provider": "cloud"},
        {"kind": "command", "provider": "rules", "model": "model"},
        {"kind": "command", "provider": "rules", "outcome": "unknown"},
        {"kind": "command", "provider": "rules", "images": -1},
        {"kind": "command", "provider": "rules", "actions": True},
        {"kind": "command", "provider": "rules", "actions": 1.5},
        {"kind": "model", "provider": "local", "duration_ms": -1},
        {"kind": "model", "provider": "local", "first_ms": float("nan")},
        {"kind": "model", "provider": "local", "cost_usd": float("inf")},
        {"kind": "speech", "provider": "local", "audio_seconds": -0.5},
        {"kind": "model", "provider": "local", "input_tokens": -1},
        {"kind": "model", "provider": "local", "output_tokens": True},
        {"kind": "model", "provider": "local", "cached_tokens": 1.5},
        {"kind": "model", "provider": "local", "reasoning_tokens": "3"},
    ],
)
def test_event_rejects_values_outside_the_contract(values):
    with pytest.raises(ValueError):
        Event(**values)
