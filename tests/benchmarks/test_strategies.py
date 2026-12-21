from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from benchmark.strategies import STRATEGIES, configure
from benchmark.tasks import load
from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL
from runtime.intelligence.policy import Policy
from runtime.intelligence.request import Request
from runtime.intelligence.routing import Routing
from runtime.routing import activity_like
from runtime.safety import StopFlag


def test_experiments_preserve_limits_and_never_persist_model_changes(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    saved = Policy(primary="key", limit_cents=75, adaptive=True)
    path.write_text(json.dumps(asdict(saved)))
    stop = StopFlag()

    controls = configure("terra", tmp_path, stop)
    controls.measurement.close()

    assert controls.policy.limit_cents == 75
    assert not controls.policy.adaptive
    assert controls.policy.recovery_model == "openai/gpt-6.1-terra"
    assert json.loads(path.read_text()) == asdict(saved)


def test_experiments_require_the_selected_gateway(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="OpenRouter"):
        configure("flash", tmp_path, StopFlag())


def test_all_interface_phrases_route_without_network_or_desktop_access(tmp_path: Path) -> None:
    tasks = load("data/eval/interface_tasks.yaml")
    counts: dict[str, int] = {}
    for name, policy in STRATEGIES.items():
        routing = Routing(policy, tmp_path / "unused", DEFAULT_MODEL)
        counts[name] = sum(check_task(routing, task.say) for task in tasks)

    assert len(tasks) == 28
    assert counts["flash"] == 0
    assert counts["routed"] == counts["reasoning"] > 0
    assert not (tmp_path / "unused").exists()


def check_task(routing: Routing, phrases: dict[str, str]) -> int:
    """Exercise each language and compare the first and recovery routes."""
    complex_count = 0
    for language in ("es", "en"):
        request = Request(language, phrases[language], None, [], None)
        first = routing.choose(request, None)
        fallback = routing.choose(request, ESCALATION_MODEL)

        if not routing.policy.allow_recovery:
            assert fallback == first
        elif not activity_like(phrases[language], language):
            assert fallback.model == routing.policy.recovery_model

        if first.category == "complex":
            assert first.model == (routing.policy.complex_model or DEFAULT_MODEL)
            assert first.reasoning
            complex_count += 1

    return complex_count
