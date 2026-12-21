from __future__ import annotations

from runtime.addressing import Addressing, Limits, unattributed_action
from runtime.fast import config
from runtime.judge.local import LocalJudge
from runtime.judge.schema import Answer, JudgeError, Question
from tests.voice.test_addressing import BRAIN_TABLE, TEXT, FakeJudge, make_command

IGNORE = "ignore"
ACT = "act"


class BrokenJudge:
    name = "broken"

    def decide(self, questions: list[Question], evidence: object, timeout_in_seconds: float) -> list[Answer]:
        raise JudgeError("no answer")


def set_unattributed(monkeypatch, value: str) -> None:
    monkeypatch.setitem(config(), "listening", {"unattributed": value})


def test_the_shipped_setting_ignores_a_sentence_no_judge_could_attribute(monkeypatch) -> None:
    set_unattributed(monkeypatch, IGNORE)
    lc, session, notes = make_command(BRAIN_TABLE, judge=None)

    lc.finish(TEXT, "en")

    assert session.calls == []
    assert any(note.get("reason") == "no judge" for note in notes)


def test_the_shipped_value_is_ignore() -> None:
    assert unattributed_action() == IGNORE


def test_a_missing_block_means_ignore(monkeypatch) -> None:
    monkeypatch.delitem(config(), "listening", raising=False)

    assert unattributed_action() == IGNORE


def test_an_unknown_value_means_ignore(monkeypatch) -> None:
    set_unattributed(monkeypatch, "whatever")

    assert unattributed_action() == IGNORE


def test_the_act_setting_acts_on_a_sentence_no_judge_could_attribute(monkeypatch) -> None:
    set_unattributed(monkeypatch, ACT)
    lc, session, notes = make_command(BRAIN_TABLE, judge=None)

    lc.finish(TEXT, "en")

    assert session.calls == [(TEXT, [])]
    assert not any(note.get("ignored") for note in notes)


def test_the_shipped_setting_ignores_a_sentence_after_a_judge_failure(monkeypatch) -> None:
    set_unattributed(monkeypatch, IGNORE)
    lc, session, notes = make_command(BRAIN_TABLE, BrokenJudge())

    lc.finish(TEXT, "en")

    assert session.calls == []
    assert any(note.get("reason") == "the judge failed" for note in notes)


def test_the_act_setting_acts_after_a_judge_failure(monkeypatch) -> None:
    set_unattributed(monkeypatch, ACT)
    lc, session, _ = make_command(BRAIN_TABLE, BrokenJudge())

    lc.finish(TEXT, "en")

    assert session.calls == [(TEXT, [])]


def test_the_act_setting_acts_after_a_local_only_answer(monkeypatch) -> None:
    set_unattributed(monkeypatch, ACT)
    lc, session, _ = make_command(BRAIN_TABLE, LocalJudge())

    lc.finish(TEXT, "en")

    assert session.calls == [(TEXT, [])]


def test_the_act_setting_still_ignores_a_model_that_judged_not_addressed(monkeypatch) -> None:
    set_unattributed(monkeypatch, ACT)
    lc, session, notes = make_command(BRAIN_TABLE, FakeJudge(0.2))

    lc.finish(TEXT, "en")

    assert session.calls == []
    assert any(note.get("reason") == "not addressed" for note in notes)


def test_the_setting_is_read_at_each_utterance(monkeypatch) -> None:
    set_unattributed(monkeypatch, ACT)
    addressing = Addressing()
    addressing.mode = "always"
    addressing.set_judge(None, Limits(threshold=0.5))

    assert addressing.ignores(TEXT, [], False) is False

    set_unattributed(monkeypatch, IGNORE)

    assert addressing.ignores(TEXT, [], False) is True
