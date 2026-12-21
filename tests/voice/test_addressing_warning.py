from __future__ import annotations

import threading
from types import SimpleNamespace

from runtime.addressing import Addressing, connected_judge
from runtime.fast import config
from runtime.judge.local import LocalJudge
from tests.voice.test_addressing import MODEL_BACKEND, FakeJudge, addressing_with


class Connection:
    def __init__(self, brain) -> None:
        self.lock = threading.RLock()
        self._generation = 0
        self.live = SimpleNamespace(cloud=SimpleNamespace(brain=brain))

    def invalidate(self) -> None:
        self._generation += 1

    def refresh(self) -> None:
        return None


def always_with(judge) -> Addressing:
    addressing = Addressing()
    addressing.mode = "always"
    addressing.set_judge(judge)

    return addressing


def test_the_no_judge_warning_is_given_in_always_mode_without_a_model() -> None:
    assert "only the commands" in always_with(None).no_judge_warning("en")


def test_the_no_judge_warning_is_given_for_a_local_only_judge() -> None:
    assert always_with(LocalJudge()).no_judge_warning("en") != ""


def test_the_no_judge_warning_is_given_when_the_connection_has_no_planner() -> None:
    addressing = always_with(connected_judge(Connection(None), lambda planner: planner, lambda: (True, "x")))

    assert addressing.no_judge_warning("en") != ""


def test_the_no_judge_warning_is_not_given_when_the_connection_has_a_planner() -> None:
    connection = Connection(FakeJudge(0.8, MODEL_BACKEND))
    addressing = always_with(connected_judge(connection, lambda planner: planner, lambda: (True, "x")))

    assert addressing.no_judge_warning("en") == ""


def test_the_no_judge_warning_is_not_given_with_a_model_judge() -> None:
    assert always_with(FakeJudge(0.8, MODEL_BACKEND)).no_judge_warning("en") == ""


def test_the_no_judge_warning_is_not_given_in_hold_mode() -> None:
    addressing = addressing_with(LocalJudge())
    addressing.mode = "hold"

    assert addressing.no_judge_warning("en") == ""


def test_the_no_judge_warning_is_given_while_the_setting_ignores_unattributed(monkeypatch) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": "ignore"})

    assert always_with(None).no_judge_warning("en") != ""


def test_the_no_judge_warning_is_not_given_when_the_setting_acts_on_unattributed(monkeypatch) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": "act"})

    assert always_with(None).no_judge_warning("en") == ""
