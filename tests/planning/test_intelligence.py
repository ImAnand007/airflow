from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from runtime import wire
from runtime.actions import parse
from runtime.axtree import Snapshot
from runtime.escalation import can_escalate
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch, VisualDispatch
from runtime.intelligence.policy import Policy, read_policy, recommended
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import BrainError, Call, ChatBrain


def test_only_the_exact_consented_pair_can_use_a_backup(tmp_path: Path) -> None:
    policy = Policy(primary="vercel", fallback="key", profile="precise")
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy
    assert policy.backup("vercel") == "key"
    assert policy.backup("auto") is None
    assert policy.selection("vercel") == recommended("vercel", "precise")
    assert policy.selection("key") is None


@pytest.mark.parametrize("changes", [{"profile": "other"}, {"limit_cents": True}, {"model": "foreign"},
                                    {"fallback": "unknown"}, {"alert_percent": 110}])
def test_malformed_settings_cannot_remove_a_limit(tmp_path: Path, changes: dict[str, object]) -> None:
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(Policy()) | changes))
    with pytest.raises(ValueError):
        read_policy(path)


def test_monthly_limit_survives_cleared_or_disabled_history(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    policy = Policy(limit_cents=100)
    allowance = Allowance(path, lambda: datetime(2026, 12, 1))
    month = allowance.reserve(policy)
    with pytest.raises(BrainError):
        allowance.reserve(policy)
    allowance.settle(month, 1.01)
    assert Store(path).set_enabled(False)
    with sqlite3.connect(path) as database:
        database.execute("DELETE FROM events")

    with pytest.raises(BrainError):
        allowance.reserve(policy)
    assert Allowance(path, lambda: datetime(2027, 1, 1)).reserve(policy) == "2027-01"


class Gateway:
    def __init__(self, name: str, status: int = 200, model: str | None = None):
        self.brain = ChatBrain(name, model=model, api_key="fake")
        self.brain.http.close()
        self.brain.http = httpx.Client(transport=httpx.MockTransport(self.respond))
        self.status = status
        self.calls = 0
        self.partial = False
        self.requests: list[httpx.Request] = []

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Return usage in the last chunk, after the terminal action."""
        self.calls += 1
        self.requests.append(request)
        text = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n'
        usage = 'data: {"usage":{"prompt_tokens":100,"completion_tokens":20}}\n'
        if self.partial:
            text = 'data: {"choices":[{"delta":{"content":"wait\\n"}}]}\n'
            usage = 'data: {"error":{"code":429}}\n'
        return httpx.Response(self.status, text=text + usage + "data: [DONE]\n")


class UsageBrain:
    cloud = True
    sees_content = True

    def __init__(self, seen: list[bool]) -> None:
        self.seen = seen
        self.log_usage = True
        self.last = Call()

    def plan(self, lang, transcript, snap, history, notes=None):
        """Record whether this brain would still write its own usage row."""
        self.seen.append(self.log_usage)
        self.last = Call(provider="claude", model="native-model")
        yield from parse("done")


def test_a_brain_that_keeps_its_own_usage_log_is_turned_off_by_the_dispatch(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    seen: list[bool] = []
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True)
    dispatch = Dispatch(UsageBrain(seen), controls)

    assert list(dispatch.plan("en", "request", None, []))[0].verb == "done"

    measurement.close()
    assert seen == [False]


def test_final_usage_is_counted_even_if_session_stops_at_done(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True)
    gateway = Gateway("gemini")
    dispatch = VisualDispatch(gateway.brain, controls)
    stream = dispatch.plan("en", "private request", None, [], picture="private image")
    assert next(stream).verb == "done"
    stream.close()
    measurement.close()

    with sqlite3.connect(path) as database:
        row = database.execute("SELECT provider, input_tokens, output_tokens, images, outcome FROM events").fetchone()
    assert row == ("gemini", 100, 20, 1, "ok")
    assert json.loads(gateway.requests[-1].content)["model"] == "gemini-3.5-flash-lite"
    assert Store(path).month_cost() == pytest.approx(0.00008)
    assert b"private" not in path.read_bytes()


def test_the_connected_account_is_told_the_window_the_request_started_in(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    gateway = Gateway("openrouter")
    dispatch = VisualDispatch(gateway.brain, Controls(Policy(), Allowance(path), measurement, lambda: True))

    dispatch.origin = Snapshot(app={"name": "Notes"}, window="Shopping list")
    list(dispatch.plan("en", "paste it here", None, []))
    measurement.close()

    said = json.loads(gateway.requests[-1].content)["messages"][-1]["content"]
    assert 'app "Notes" window "Shopping list"' in said


@pytest.mark.parametrize("status,expected", [(401, 0), (402, 1), (429, 1), (500, 0)])
def test_only_a_quota_response_can_start_a_backup(tmp_path: Path, status: int, expected: int) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("vercel")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", status).brain, controls)
    assert can_escalate(dispatch)
    if expected:
        assert list(dispatch.plan("en", "request", None, []))[0].verb == "done"
    else:
        with pytest.raises(BrainError):
            list(dispatch.plan("en", "request", None, []))
    measurement.close()
    assert backup.calls == expected


@pytest.mark.parametrize("failure", [httpx.ReadTimeout("silent"), httpx.ConnectError("lost"), 503])
def test_a_request_that_was_lost_before_any_line_is_sent_once_more(tmp_path: Path, failure: Exception | int) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    gateway = Gateway("openrouter")

    def loses_the_first(request: httpx.Request) -> httpx.Response:
        answer = gateway.respond(request)
        if gateway.calls > 1:
            return answer
        if isinstance(failure, int):
            return httpx.Response(failure)
        raise failure

    gateway.brain.http = httpx.Client(transport=httpx.MockTransport(loses_the_first))
    dispatch = VisualDispatch(gateway.brain, Controls(Policy(), Allowance(path), measurement, lambda: True))

    assert [action.verb for action in dispatch.plan("en", "request", None, [])] == ["done"]
    measurement.close()
    assert gateway.calls == 2


def test_a_request_that_keeps_being_lost_is_given_up(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    gateway = Gateway("openrouter", 503)
    dispatch = VisualDispatch(gateway.brain, Controls(Policy(), Allowance(path), measurement, lambda: True))
    dispatch.resend_pauses = (0.0, 0.0)

    with pytest.raises(BrainError):
        list(dispatch.plan("en", "request", None, []))
    measurement.close()
    assert gateway.calls == 3


def test_quota_after_a_partial_action_never_replays_it(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("gemini")
    primary = Gateway("vercel")
    primary.partial = True
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(primary.brain, controls)

    with pytest.raises(BrainError):
        list(dispatch.plan("en", "request", None, []))
    measurement.close()
    assert not backup.calls


@pytest.mark.parametrize("account", ["gemini", "vercel"])
def test_new_account_names_round_trip_without_credentials(account: str) -> None:
    request = wire.SettingsSet(wire.Changes(account=account, cloud="auto"))
    assert wire.decode(wire.encode(request)) == request
    assert json.loads(wire.encode(request))["changes"] == {"cloud": "auto", "account": account}


def test_unknown_cost_and_concurrent_calls_cannot_bypass_an_active_limit(tmp_path: Path) -> None:
    allowance = Allowance(tmp_path / "usage.sqlite3", lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    policy = Policy(limit_cents=50)
    month = allowance.reserve(policy)
    allowance.settle(month, None)
    with pytest.raises(BrainError):
        allowance.reserve(policy)
    assert allowance.reserve(Policy()) is None


def test_account_change_prevents_an_in_flight_request_from_using_the_backup(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    primary = Gateway("gemini", 429)
    backup = Gateway("openrouter")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: primary.calls == 0, lambda: backup.brain)
    dispatch = VisualDispatch(primary.brain, controls)
    with pytest.raises(BrainError):
        list(dispatch.plan("en", "request", None, []))
    measurement.close()
    assert backup.calls == 0
