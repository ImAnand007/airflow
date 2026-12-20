import pytest

from runtime import lang, negation
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.progress.goals import direct_list_goal, parse_goal
from tests.commands.test_locallist import ListSession, run
from tests.support.live_fakes import Cloud


def _request(code: str, target: str) -> str:
    pack = lang.document(code)
    action = pack["list_navigation"]["actions"][0]
    condition = pack["visible_goals"]["list_row"][0].format(text=target)
    return action + " " + condition


@pytest.mark.parametrize("code", [code for code in lang.available() if lang.document(code).get("visible_goals")])
def test_a_complete_navigation_condition_is_not_a_negated_action(code: str) -> None:
    session = ListSession()
    result = run(session, _request(code, "Item 19"), code)

    assert not result.error and not result.brain_calls
    assert session.ex.ran == ["scroll down"] * 19


@pytest.mark.parametrize(("code", "negative"), [
    ("hr", "ne"), ("hu", "nem"), ("it", "non"), ("pl", "nie"), ("ru", "не"), ("sl", "ne"), ("uk", "не"),
])
def test_negative_action_or_target_stays_blocked(code: str, negative: str) -> None:
    for text in (negative + " " + _request(code, "Item 19"), _request(code, negative + " Item 19")):
        assert negation.guard(text, code).holds
        session = ListSession()
        run(session, text, code)
        assert not session.ex.ran


@pytest.mark.parametrize("text", [
    "non scorrere finché non trovi Item 19 nella lista",
    "scorri finché non trovi elimina nella lista",
    "scorri finché non trovi Item 19 nella lista, poi cancella",
    "scorri finché non trovi Item 19 e non proseguire nella lista",
])
def test_negative_or_risky_payloads_never_enable_list_traversal(text: str) -> None:
    session = ListSession()
    run(session, text, "it")
    assert not session.ex.ran


@pytest.mark.parametrize("prefix", ["'", "‘", '"', "Alpha '", "Alpha ", ""])
def test_only_a_complete_pack_action_can_contain_a_leading_apostrophe(prefix: str) -> None:
    text = prefix + _request("mt", "Item 19")
    assert bool(direct_list_goal(text, "mt")) == (not prefix)
    assert bool(parse_goal(text, "mt")) == (not prefix)


def test_a_local_condition_cannot_release_a_hold_to_a_connected_planner() -> None:
    session = ListSession()
    cloud = Cloud()
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    command = LiveCommand(session, session.ex, router=router, cloud=cloud, log=lambda *_: None, decide=lambda note: None)
    try:
        text = _request("it", "Item 19")
        assert negation.guard(text, "it").holds
        result = command.finish(text, "it")
        assert result.answer and not session.ex.ran and not cloud.calls
    finally:
        command.close()


def test_a_late_negation_cancels_a_partial_traversal_before_any_scroll() -> None:
    session = ListSession()
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    command = LiveCommand(session, session.ex, router=router, log=lambda *_: None, decide=lambda note: None)
    try:
        text = _request("it", "Item 19")
        command.update(text, "it", quiet_ms=600)
        command.update(text, "it", quiet_ms=600)
        result = command.finish(text + ", non farlo", "it")
        assert result.answer and not session.ex.ran
    finally:
        command.close()
