import pytest

from runtime.actions import Action, parse_line
from runtime.chain import STALE_CHAIN
from runtime.mcp.enums import TaskStatus
from runtime.mcp.identity import POINT_UNVERIFIED
from runtime.result import NOOP, Result, STALE
from runtime.revision import STALE_READ
from tests.protocol.test_mcp_identity import call_act, element_id, make_facade, wait_for_status


def test_a_mode_transition_invalidates_the_visible_observation_until_a_fresh_one() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"
    facade.set_mode("dry-run")
    facade.set_mode("act")

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []

    facade.observe(False)
    fresh = facade.act(parse_line(f"press #{go}"), "en")

    assert fresh.is_ok is True
    assert executor.ran == [f"press #{go}"]


def test_a_completed_task_invalidates_the_visible_observation_until_a_fresh_one() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"

    identifier = facade.run_task("open the notes", "en")

    assert wait_for_status(facade, identifier) == TaskStatus.DONE
    outcome = facade.act(parse_line(f"press #{go}"), "en")
    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []

    facade.observe(False)
    fresh = facade.act(parse_line(f"press #{go}"), "en")
    assert fresh.is_ok is True
    assert executor.ran == [f"press #{go}"]


def test_a_judge_call_invalidates_the_visible_observation() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"

    facade.judge("is it open", "en")
    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []


def test_a_set_mode_call_with_the_same_mode_invalidates_the_visible_observation() -> None:
    facade, executor, _, nodes = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    nodes["go"]["AXTitle"] = "Changed"

    facade.set_mode("act")
    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []


@pytest.mark.parametrize("line", ["wait", "done", 'answer "ok"'])
def test_a_successful_noop_keeps_the_previous_real_step_for_chain_checks(line: str) -> None:
    facade, executor, _, _ = make_facade()
    executor.result_factory = lambda action, snapshot: Result(
        "done", action.line(), target_app="/Applications/Safari.app", new_tab=True)

    result = call_act(facade, ['open_url "https://example.org/" tab', line, "key cmd+f"])

    assert result["isError"] is True
    assert STALE_CHAIN in result["content"][0]["text"]
    assert executor.ran == ['open_url "https://example.org/" tab', line]


@pytest.mark.parametrize("line", ["wait", "done", 'answer "ok"'])
def test_a_successful_noop_with_a_noop_result_keeps_the_previous_real_step(line: str) -> None:
    facade, executor, _, _ = make_facade()

    def result_for(action: Action, snapshot: object) -> Result:
        if action.line() == line:
            return Result(NOOP, action.line(), detail="ok")
        return Result("done", action.line(), target_app="/Applications/Safari.app", new_tab=True)

    executor.result_factory = result_for

    result = call_act(facade, ['open_url "https://example.org/" tab', line, "key cmd+f"])

    assert result["isError"] is True
    assert STALE_CHAIN in result["content"][0]["text"]
    assert executor.ran == ['open_url "https://example.org/" tab', line]


def test_an_element_line_before_any_observation_is_rejected_in_live_mode() -> None:
    facade, executor, _, _ = make_facade()

    outcome = facade.act(parse_line("press #1"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert outcome.is_ok is False
    assert executor.ran == []


def test_a_nonlive_service_still_accepts_a_first_element_line_unobserved() -> None:
    facade, executor, _, _ = make_facade(mode="dry-run", is_service_dry=True)

    outcome = facade.act(parse_line("press #1"), "en")

    assert outcome.is_ok is True
    assert executor.ran == ["press #1"]


def test_an_element_line_runs_once_a_live_observation_is_remembered() -> None:
    facade, executor, _, _ = make_facade()
    go = element_id(facade.observe(False).text, "Go")

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.is_ok is True
    assert executor.ran == [f"press #{go}"]


def test_a_point_action_before_any_observation_is_refused() -> None:
    facade, executor, _, _ = make_facade()

    outcome = facade.act(parse_line("press #1 10 10"), "en")

    assert outcome.status == STALE
    assert outcome.detail == POINT_UNVERIFIED
    assert outcome.is_ok is False
    assert executor.ran == []


@pytest.mark.parametrize("line", ["press #{go} 10 10", "open #{go} 10 10", "menu #{go} 10 10",
                                  "drag #{go} 10 10 20 20"])
def test_a_point_action_after_observation_is_refused_without_pixel_validation(line: str) -> None:
    facade, executor, _, _ = make_facade()
    go = element_id(facade.observe(False).text, "Go")

    outcome = facade.act(parse_line(line.format(go=go)), "en")

    assert outcome.status == STALE
    assert outcome.detail == POINT_UNVERIFIED
    assert outcome.is_ok is False
    assert executor.ran == []


def test_a_point_action_after_a_job_is_refused_until_a_fresh_observation() -> None:
    facade, executor, _, _ = make_facade()
    go = element_id(facade.observe(False).text, "Go")
    facade.set_mode("dry-run")
    facade.set_mode("act")

    outcome = facade.act(parse_line(f"press #{go} 10 10"), "en")

    assert outcome.status == STALE
    assert outcome.detail == POINT_UNVERIFIED
    assert executor.ran == []

    facade.observe(False)
    still_refused = facade.act(parse_line(f"press #{go} 10 10"), "en")

    assert still_refused.status == STALE
    assert still_refused.detail == POINT_UNVERIFIED
    assert executor.ran == []
