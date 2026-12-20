from __future__ import annotations

from runtime.actiontiming import EFFECT_VERBS, NON_EFFECT_VERBS
from runtime.actions import VERBS, Action
from runtime.guide.policy import allows, showing_verbs


def test_every_acting_verb_is_refused() -> None:
    for verb in sorted(EFFECT_VERBS):
        decision = allows(Action(verb))

        assert not decision.allowed
        assert verb in decision.reason


def test_every_showing_verb_passes() -> None:
    for verb in sorted(showing_verbs()):
        assert allows(Action(verb)).allowed


def test_the_showing_verbs_are_real_and_change_nothing() -> None:
    verbs = showing_verbs()

    assert verbs
    assert verbs <= set(VERBS)
    assert verbs <= NON_EFFECT_VERBS


def test_every_verb_of_the_action_table_is_decided() -> None:
    for verb in VERBS:
        assert allows(Action(verb)).allowed == (verb in showing_verbs())


def test_an_unknown_verb_is_refused() -> None:
    decision = allows(Action("invented"))

    assert not decision.allowed
    assert "invented" in decision.reason


def test_an_allowed_decision_tells_the_planner_nothing() -> None:
    assert allows(Action("draw")).reason == ""


def test_a_refusal_names_the_verb_and_says_what_to_do() -> None:
    reason = allows(Action("press")).reason

    assert "press" in reason
    assert "point" in reason
