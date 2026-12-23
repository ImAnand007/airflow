from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import announcing, apps, axtree, captureprobe, host, lang, pointwords, warmup
from runtime.guards import GuardSet
from runtime.safety import StopFlag
from runtime.service import Service


class Rules:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def commands(self, code: str) -> None:
        self.asked.append(code)


def test_a_start_takes_every_step_in_order_although_one_fails() -> None:
    taken: list[str] = []

    def broken() -> None:
        taken.append("broken")
        raise OSError("gone")

    warmup.start([lambda: taken.append("first"), broken, lambda: taken.append("last")]).join(5)

    assert taken == ["first", "broken", "last"]


@pytest.mark.parametrize(("language", "asked"), [("auto", ["es", "en"]), ("en", ["en"]), ("fr", ["fr"])])
def test_the_apps_come_first_then_only_the_languages_a_command_is_likely_to_be_in(
        language: str, asked: list[str]) -> None:
    rules = Rules()
    installed_apps, *languages, words = warmup.steps_for(rules, language)
    for step in languages:
        step()

    assert sorted(rules.asked) == sorted(asked)
    assert (installed_apps, words) == (apps.index, pointwords.warm)


def test_the_word_that_asks_the_rules_is_no_command_in_any_language() -> None:
    from runtime.fast import Router

    assert not any(Router().understood(warmup.A_WORD, code) for code in lang.available())


class Reader(SimpleNamespace):
    def trusted(self) -> bool:
        return True


class Watcher:
    is_healthy = True


class Built(Service):
    """A service whose start loads no model and reaches no planner."""

    def _new_guards(self) -> GuardSet:
        return GuardSet(StopFlag(), Watcher(), Watcher())

    def _fetch_models(self) -> None:
        return None

    def _load_models(self) -> None:
        self.brain, self.trigger, self.backend = SimpleNamespace(cloud=False), None, None

    def _connect_planner(self, automatic: bool) -> None:
        return None


def test_a_start_ends_by_making_the_first_command_ready_in_the_language_of_the_person(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    started: list[object] = []
    monkeypatch.setenv("AIRFLOW_MEMORY", str(tmp_path / "memory.json"))
    monkeypatch.setenv("AIRFLOW_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setattr(Service, "_guards", None)
    monkeypatch.setattr(host, "_HOST", SimpleNamespace(screen=None))
    monkeypatch.setattr(axtree, "make_reader", Reader)
    monkeypatch.setattr(announcing, "build", lambda: None)
    monkeypatch.setattr(captureprobe, "start_watch", lambda *_: None)
    monkeypatch.setattr(warmup, "steps_for", lambda router, language: [(router, language)])
    monkeypatch.setattr(warmup, "start", lambda steps: started.extend(steps))

    service = Built(lang="fr", overlay=False)
    service.build()

    assert started == [(service.live.router, "fr")]
