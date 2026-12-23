from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

import action as selector
from action.ruled import RulesOnly
from runtime import capacity
from runtime.planner import BrainError
from runtime.service import Service

MISSING_SELECTOR_MESSAGE = (
    "the local selector is missing (models/selector); refusing to use the cloud "
    "without an explicit provider (set AIRFLOW_BRAIN=local|openrouter or install the weights)"
)


@contextmanager
def capacity_policy(gigabytes: int) -> Iterator[None]:
    previous = capacity._current
    capacity._current = capacity.settings(lambda: gigabytes * capacity.GIGABYTE)
    try:
        yield
    finally:
        capacity._current = previous


def clear_brain_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIRFLOW_BRAIN", raising=False)
    monkeypatch.delenv("CHE_BRAIN", raising=False)


class FakeBrain:
    cloud = False


class PreflightService(Service):
    def __init__(self, brain_name: str | None = None, is_selector_trained: bool = True) -> None:
        super().__init__(brain=brain_name, overlay=False)
        self.is_selector_trained = is_selector_trained
        self.loaded: list[str] = []

    def _load_selector(self) -> object:
        self.loaded.append("selector")
        return FakeBrain()

    def _load_trigger(self) -> object:
        self.loaded.append("trigger")
        return object()

    def _load_speech(self, language: str | None = None) -> object:
        self.loaded.append("speech")
        return object()

    def _selector_is_trained(self) -> bool:
        return self.is_selector_trained


@pytest.mark.parametrize(
    "brain_name, environment_name",
    [
        ("mlx", None),
        (None, "mlx"),
        ("mlx", "openrouter"),
    ],
)
def test_a_named_selector_that_is_missing_fails_before_loaders_start(
    brain_name: str | None,
    environment_name: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_brain_environment(monkeypatch)
    if environment_name is not None:
        monkeypatch.setenv("AIRFLOW_BRAIN", environment_name)
    service = PreflightService(brain_name, is_selector_trained=False)

    with pytest.raises(BrainError) as caught:
        service._load_models()

    assert str(caught.value) == MISSING_SELECTOR_MESSAGE
    assert service.loaded == []


@pytest.mark.parametrize(
    "brain_name, environment_name",
    [
        ("local", None),
        ("openrouter", None),
        (None, "local"),
        (None, "openrouter"),
    ],
)
def test_explicit_brain_skips_selector_preflight(
    brain_name: str | None,
    environment_name: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_brain_environment(monkeypatch)
    if environment_name is not None:
        monkeypatch.setenv("AIRFLOW_BRAIN", environment_name)
    service = PreflightService(brain_name, is_selector_trained=False)

    with capacity_policy(8):
        service._load_models()

    assert service.loaded == ["selector", "trigger", "speech"]


@pytest.mark.parametrize("brain_name, environment_name", [(None, None), ("auto", None), (None, "auto")])
def test_the_default_start_goes_on_without_the_selector(
    brain_name: str | None,
    environment_name: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_brain_environment(monkeypatch)
    if environment_name is not None:
        monkeypatch.setenv("AIRFLOW_BRAIN", environment_name)
    service = PreflightService(brain_name, is_selector_trained=False)

    with capacity_policy(8):
        service._load_models()

    assert service.loaded == ["selector", "trigger", "speech"]
    assert isinstance(selector.make(brain_name, is_trained=lambda: False), RulesOnly)


def test_a_trained_default_selector_loads_every_model(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_brain_environment(monkeypatch)
    service = PreflightService(is_selector_trained=True)

    with capacity_policy(8):
        service._load_models()

    assert service.loaded == ["selector", "trigger", "speech"]


def test_preflight_raises_the_same_error_as_make() -> None:
    with pytest.raises(BrainError) as from_make:
        selector.make("mlx", is_trained=lambda: False)
    with pytest.raises(BrainError) as from_preflight:
        selector.require_selector("mlx", is_trained=lambda: False)

    assert str(from_preflight.value) == str(from_make.value)
