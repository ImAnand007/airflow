from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from runtime import settingslive, vendors, wiretypes
from runtime.intelligence.connection import Connection
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import FLASH, LITE, MODELS, Policy, read_policy
from runtime.planner import Call, ChatBrain
from runtime.providers.base import Brain, Provider
from runtime.revision import Revision
from runtime.safety import StopFlag

UNAVAILABLE = "Cloud planner unavailable. Check Intelligence settings."


class FakeLive:
    def __init__(self) -> None:
        stop = StopFlag()
        self.ex = SimpleNamespace(stop=stop, dry_run=True)
        self.session = SimpleNamespace(reader=object())
        self.revision = Revision(stop)
        self.cloud = None
        self.plans = None
        self.measurement = None

    def _tell_looked(self, app: str, is_surface: bool) -> None:
        return None

    def _tell_checking(self, is_checking: bool) -> None:
        return None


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


class FakeBrain:
    cloud = True
    sees_content = True
    last = Call()


class FakeLivePlanner:
    def __init__(self, primary: ChatBrain, controls: Controls) -> None:
        self.primary = primary
        self.controls = controls


def refuse_request(request: httpx.Request) -> httpx.Response:
    raise AssertionError("unexpected network request")


def reject_live(brain: ChatBrain, controls: Controls) -> Brain:
    raise AssertionError("the live planner must not be built")


@pytest.fixture
def brains() -> Iterator[list[ChatBrain]]:
    created: list[ChatBrain] = []
    yield created

    for brain in created:
        brain.http.close()


@pytest.fixture
def policy_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", "gemini")
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    monkeypatch.delenv("FREEFALL_ROUTING", raising=False)
    monkeypatch.delenv("CHE_ROUTING", raising=False)

    return tmp_path / "intelligence.json"


def make_brain(brains: list[ChatBrain], provider: str = "gemini") -> ChatBrain:
    brain = ChatBrain(provider, api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(refuse_request))
    brains.append(brain)

    return brain


def test_gemini_live_defaults_to_false_and_old_settings_load(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    path.write_text(
        '{"primary":"gemini","fallback":"none","profile":"balanced","model":"","limit_cents":0,'
        '"alert_percent":80}',
        encoding="utf-8",
    )

    policy = read_policy(path)

    assert Policy().gemini_live is False
    assert policy == Policy(primary="gemini")
    assert policy.gemini_live is False
    assert (MODELS["gemini"][0], MODELS["gemini"][-1]) == (LITE, FLASH)
    assert "gemini-live-1" not in MODELS["gemini"]


def test_saved_gemini_live_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "intelligence.json"
    policy = Policy(primary="gemini", gemini_live=True)
    path.write_text(json.dumps(asdict(policy)), encoding="utf-8")

    assert read_policy(path) == policy


@pytest.mark.parametrize("value", [1, 0, "true", None, []])
def test_gemini_live_must_be_a_boolean(tmp_path: Path, value: object) -> None:
    path = tmp_path / "intelligence.json"
    settings = asdict(Policy(primary="gemini")) | {"gemini_live": value}
    path.write_text(json.dumps(settings), encoding="utf-8")

    with pytest.raises(ValueError):
        read_policy(path)


@pytest.mark.parametrize("changes", [
    {"primary": "key"},
    {"primary": "vercel"},
    {"primary": "none"},
    {"model": LITE},
    {"fallback": "key"},
    {"fallback": "gemini"},
    {"limit_cents": 1},
])
def test_gemini_live_requires_gemini_without_model_fallback_or_limit(
    tmp_path: Path, changes: dict[str, object],
) -> None:
    path = tmp_path / "intelligence.json"
    settings = asdict(Policy(primary="gemini", gemini_live=True)) | changes
    path.write_text(json.dumps(settings), encoding="utf-8")

    with pytest.raises(ValueError):
        read_policy(path)


def test_gemini_live_selects_live_planner_for_compatible_gemini_primary(
    policy_path: Path, tmp_path: Path, brains: list[ChatBrain],
) -> None:
    policy = Policy(primary="gemini", gemini_live=True)
    policy_path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    primary = make_brain(brains)
    requested: list[str] = []
    planners: list[FakeLivePlanner] = []

    def build_live_planner(brain: ChatBrain, controls: Controls) -> Brain:
        planner = FakeLivePlanner(brain, controls)
        planners.append(planner)
        return planner

    def choose(account: str) -> Provider:
        requested.append(account)
        return FakeProvider(lambda: primary)

    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append, choose=choose,
                            build_live_planner=build_live_planner)
    connection.refresh()

    assert warnings == []
    assert requested == ["gemini"]
    assert len(planners) == 1
    assert live.cloud.brain is planners[0]
    assert planners[0].primary is primary
    assert planners[0].controls.policy == policy
    assert planners[0].controls.backup is None
    assert planners[0].controls.revision is live.revision
    assert planners[0].controls.current() is True

    connection.invalidate()

    assert planners[0].controls.current() is False


def test_gemini_live_false_keeps_visual_dispatch(
    policy_path: Path, tmp_path: Path, brains: list[ChatBrain],
) -> None:
    policy = Policy(primary="gemini")
    policy_path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    primary = make_brain(brains)
    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append,
                            choose=lambda account: FakeProvider(lambda: primary),
                            build_live_planner=reject_live)
    connection.refresh()

    assert warnings == []
    assert isinstance(live.cloud.brain, VisualDispatch)
    assert live.cloud.brain.primary is primary


@pytest.mark.parametrize(("environment", "expected_requested"), [
    ({"FREEFALL_CLOUD": "0"}, []),
    ({"FREEFALL_PLANNER": "key"}, ["key"]),
    ({"FREEFALL_PLANNER": "vercel"}, ["vercel"]),
    ({"FREEFALL_PLANNER": "auto"}, ["auto"]),
])
def test_gemini_live_policy_only_applies_to_its_own_primary(
    policy_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    environment: dict[str, str], expected_requested: list[str],
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    policy = Policy(primary="gemini", gemini_live=True)
    policy_path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    requested: list[str] = []

    def choose(account: str) -> Provider:
        requested.append(account)
        return FakeProvider(FakeBrain)

    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append, choose=choose,
                            build_live_planner=reject_live)
    connection.refresh()

    assert requested == expected_requested
    assert (live.cloud is None) is (not expected_requested)
    assert (live.plans is None) is (not expected_requested)
    assert warnings == []


@pytest.mark.parametrize("kind", ["other_provider", "not_chat"])
def test_gemini_live_rejects_an_incompatible_primary(
    policy_path: Path, tmp_path: Path, brains: list[ChatBrain], kind: str,
) -> None:
    policy = Policy(primary="gemini", gemini_live=True)
    policy_path.write_text(json.dumps(asdict(policy)), encoding="utf-8")
    primary = make_brain(brains, provider="vercel") if kind == "other_provider" else FakeBrain()
    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append,
                            choose=lambda account: FakeProvider(lambda: primary),
                            build_live_planner=reject_live)
    connection.refresh()

    assert live.cloud is None
    assert warnings == [UNAVAILABLE]


def test_storing_a_key_invalidates_and_rebuilds_the_connection_on_the_next_refresh(
    policy_path: Path, tmp_path: Path,
) -> None:
    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append,
                            choose=lambda account: FakeProvider(FakeBrain))
    connection.refresh()
    first_session = live.cloud
    first_dispatch = first_session.brain
    service = SimpleNamespace(connection=connection)

    sent: list[object] = []
    vendors.store_key(wiretypes.KeySet("groq", "new-key"),
                      settingslive.invalidate_after_key_store(sent.append, service),
                      lambda variable, value: True,
                      lambda: wiretypes.Accounts(False, False, False),
                      folder=tmp_path)
    connection.refresh()

    assert warnings == []
    assert live.cloud is not None and live.cloud is not first_session
    assert live.cloud.brain is not first_dispatch
    assert first_dispatch.controls.current() is False
