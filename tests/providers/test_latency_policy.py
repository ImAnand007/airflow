from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path

import httpx
import pytest

from runtime.intelligence.connection import Connection
from runtime.intelligence.policy import Policy, read_policy
from runtime.planner import ChatBrain
from runtime.providers.base import Brain, Provider
from runtime.revision import Revision
from runtime.safety import StopFlag

Choose = Callable[[str], Provider | None]


class FakeProvider:
    name = "fake"

    def __init__(self, factory: Callable[[], Brain]) -> None:
        self._factory = factory

    def usable(self) -> bool:
        return True

    def warm(self) -> None:
        return None

    def brain(self) -> Brain:
        return self._factory()


class FakeExecutor:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()


class FakeSession:
    reader = object()


class FakeLive:
    def __init__(self) -> None:
        self.ex = FakeExecutor()
        self.session = FakeSession()
        self.revision = Revision(self.ex.stop)
        self.cloud = None
        self.plans = None
        self.measurement = None

    def _tell_looked(self, app: str, is_surface: bool) -> None:
        return None

    def _tell_checking(self, is_checking: bool) -> None:
        return None


def refuse_request(request: httpx.Request) -> httpx.Response:
    raise AssertionError("unexpected request")


@pytest.fixture
def brains() -> Iterator[list[ChatBrain]]:
    created: list[ChatBrain] = []
    yield created
    for brain in created:
        brain.http.close()


def make_brain(brains: list[ChatBrain], provider: str = "openrouter",
               base_url: str | None = None) -> ChatBrain:
    brain = ChatBrain(provider, base_url=base_url, api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(refuse_request))
    brains.append(brain)
    return brain


@pytest.fixture(autouse=True)
def clear_routing_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_ROUTING", raising=False)
    monkeypatch.delenv("CHE_ROUTING", raising=False)


@pytest.fixture
def connect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[Policy, Choose | None], Connection]:
    def connect(policy: Policy, choose: Choose | None = None) -> Connection:
        path = tmp_path / "intelligence.json"
        path.write_text(json.dumps(asdict(policy)))
        monkeypatch.setenv("FREEFALL_CLOUD", "1")
        monkeypatch.setenv("FREEFALL_PLANNER", "key")
        monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
        live = FakeLive()
        connection = Connection(live, tmp_path, lambda message: None, choose=choose)
        connection.refresh()
        return connection

    return connect


def test_latency_routing_defaults_to_false_and_old_settings_still_load(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    path.write_text('{"primary":"key","fallback":"none","profile":"balanced","model":"","limit_cents":75,'
                    '"alert_percent":80}')

    policy = read_policy(path)

    assert Policy().latency_routing is False
    assert policy == Policy(primary="key", limit_cents=75)


def test_saved_openrouter_latency_routing_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    policy = Policy(primary="key", latency_routing=True)
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy


def test_false_latency_routing_is_accepted_for_other_primary_accounts(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    policy = Policy(primary="vercel", latency_routing=False)
    path.write_text(json.dumps(asdict(policy)))

    assert read_policy(path) == policy


@pytest.mark.parametrize("changes", [
    {"latency_routing": 1}, {"latency_routing": "true"}, {"latency_routing": None},
    {"latency_routing": True, "primary": "vercel"}, {"latency_routing": True, "primary": "gemini"},
])
def test_invalid_latency_routing_is_rejected(tmp_path: Path, changes: dict[str, object]) -> None:
    path = tmp_path / "intelligence.json"
    path.write_text(json.dumps(asdict(Policy()) | changes))

    with pytest.raises(ValueError):
        read_policy(path)


def test_saved_latency_routing_reaches_primary_and_backup_openrouter_planners(
    connect: Callable[[Policy, Choose | None], Connection], brains: list[ChatBrain],
) -> None:
    providers = {
        "key": FakeProvider(lambda: make_brain(brains)),
        "vercel": FakeProvider(lambda: make_brain(brains)),
    }
    policy = Policy(primary="key", fallback="vercel", latency_routing=True)

    connection = connect(policy, providers.get)
    dispatch = connection.live.cloud.brain
    primary = dispatch.primary
    backup = dispatch.controls.backup()

    assert len(brains) == 2
    assert primary is not backup
    assert primary.is_latency_routed is True
    assert backup.is_latency_routed is True


@pytest.mark.parametrize(("is_saved", "routing", "expected"), [
    (True, "", False), (True, "default", False), (False, "latency", True), (True, " LATENCY ", True),
])
def test_freefall_routing_takes_precedence_over_saved_policy(
    connect: Callable[[Policy, Choose | None], Connection], brains: list[ChatBrain],
    monkeypatch: pytest.MonkeyPatch, is_saved: bool, routing: str, expected: bool,
) -> None:
    monkeypatch.setenv("FREEFALL_ROUTING", routing)
    providers = {"key": FakeProvider(lambda: make_brain(brains))}
    policy = Policy(primary="key", latency_routing=is_saved)

    connection = connect(policy, providers.get)

    assert connection.live.cloud.brain.primary.is_latency_routed is expected


def test_saved_latency_routing_does_not_change_custom_openrouter_endpoints(
    connect: Callable[[Policy, Choose | None], Connection], brains: list[ChatBrain],
) -> None:
    providers = {"key": FakeProvider(lambda: make_brain(brains, base_url="https://custom.example/v1"))}
    policy = Policy(primary="key", latency_routing=True)

    connection = connect(policy, providers.get)

    assert connection.live.cloud.brain.primary.is_latency_routed is False


def test_saved_latency_routing_does_not_apply_to_other_planner_providers(
    connect: Callable[[Policy, Choose | None], Connection], brains: list[ChatBrain],
) -> None:
    providers = {
        "key": FakeProvider(lambda: make_brain(brains)),
        "vercel": FakeProvider(lambda: make_brain(brains, provider="vercel")),
    }
    policy = Policy(primary="key", fallback="vercel", latency_routing=True)

    connection = connect(policy, providers.get)
    dispatch = connection.live.cloud.brain
    backup = dispatch.controls.backup()

    assert dispatch.primary.is_latency_routed is True
    assert backup.is_latency_routed is False
