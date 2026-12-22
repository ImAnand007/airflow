from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.intelligence.connection import Connection, _build
from runtime.intelligence.policy import MODELS, Policy
from runtime.planner import BrainError, system_prompt, user_message
from runtime.providers import discovery
from runtime.providers.catalogue import settings_for
from runtime.providers.chatgpt import STRICT_FLAGS as CODEX_FLAGS, ChatGptProvider
from runtime.providers.claude import STRICT_FLAGS as CLAUDE_FLAGS, ClaudeProvider
from runtime.providers.process import Runner
from runtime.providers.program import ProgramBrain
from runtime.revision import Revision
from runtime.stopflag import StopFlag

from tests.support.providers_fakes import FakeProcess, FakeRunner, StubProvider, installed_only

CLAUDE_SETTINGS = settings_for("claude")
CHATGPT_SETTINGS = settings_for("chatgpt")
DEFAULT_CLAUDE = CLAUDE_SETTINGS.model
DEFAULT_CHATGPT = CHATGPT_SETTINGS.model
CLAUDE_MODELS = MODELS["claude"]
HAIKU = next(model for model in CLAUDE_MODELS if "haiku" in model.lower())
OTHER_CLAUDE = next(model for model in CLAUDE_MODELS if model != DEFAULT_CLAUDE and "haiku" not in model.lower())
OTHER_CHATGPT = next(model for model in MODELS["chatgpt"] if model != DEFAULT_CHATGPT)
FOREIGN_CHATGPT = next(model for model in MODELS["chatgpt"] if model not in CLAUDE_MODELS)
CLAUDE_EVENTS = [
    json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                  "delta": {"type": "text_delta", "text": "done\n"}}}),
    json.dumps({"type": "stream_event", "event": {"type": "message_stop"}})]
CODEX_EVENTS = [json.dumps({"type": "item.completed", "item": {"id": "a", "type": "agent_message",
                                                             "text": "done\n"}})]


class SequentialRunner:
    def __init__(self, processes: list[FakeProcess]) -> None:
        self._processes = processes
        self.calls: list[tuple[list[str], str, float]] = []

    def __call__(self, argv: Sequence[str], cwd: str, timeout_in_seconds: float) -> FakeProcess:
        self.calls.append((list(argv), cwd, timeout_in_seconds))
        return self._processes[len(self.calls) - 1]


UNSUPPORTED_PROVIDER = SimpleNamespace(name="unsupported", brain=lambda: object())


def provider_for(account: str, runner: Runner, folder: Path) -> ClaudeProvider | ChatGptProvider:
    settings, program = ((CLAUDE_SETTINGS, ClaudeProvider) if account == "claude"
                         else (CHATGPT_SETTINGS, ChatGptProvider))
    return program(settings, which=installed_only(settings.binary), runner=runner, cwd=str(folder), sees_content=True)


def claude_plan(model: str, folder: Path) -> tuple[ClaudeProvider, ProgramBrain, FakeRunner]:
    runner = FakeRunner(FakeProcess(lines=CLAUDE_EVENTS))
    provider = provider_for("claude", runner, folder)
    brain = _build("claude", model, choose=lambda account: provider)
    list(brain.plan("en", "run", None, []))
    return provider, brain, runner


@pytest.mark.parametrize(("model", "expected_effort"), [(OTHER_CLAUDE, "low"), (HAIKU, None)])
def test_selected_claude_model_reaches_argv_strict_flags_and_call(
        tmp_path: Path, model: str, expected_effort: str | None) -> None:
    provider, brain, runner = claude_plan(model, tmp_path)
    argv, cwd, timeout = runner.calls[0]
    strict = argv.index(CLAUDE_FLAGS[0])

    assert argv[0] == "/opt/bin/claude" and argv[argv.index("--model") + 1] == model
    assert ("--effort" in argv) is (expected_effort is not None)
    if expected_effort is not None:
        assert argv[argv.index("--effort") + 1] == expected_effort
    assert argv[strict:strict + len(CLAUDE_FLAGS)] == list(CLAUDE_FLAGS)
    assert argv[argv.index("--system-prompt") + 1] == system_prompt()
    assert argv[argv.index("-p") + 1] == user_message("en", "run", None, [], values=True)
    assert (cwd, timeout) == (str(tmp_path), CLAUDE_SETTINGS.timeout_in_seconds)
    assert brain.model == brain.last.model == model and provider.brain().model == DEFAULT_CLAUDE


def test_selected_chatgpt_model_reaches_argv_strict_flags_and_call(tmp_path: Path) -> None:
    runner = FakeRunner(FakeProcess(lines=CODEX_EVENTS))
    provider = provider_for("chatgpt", runner, tmp_path)
    brain = _build("chatgpt", OTHER_CHATGPT, choose=lambda account: provider)
    list(brain.plan("en", "run", None, []))
    argv, cwd, timeout = runner.calls[0]
    strict = argv.index(CODEX_FLAGS[0])

    assert argv[0] == "/opt/bin/codex" and argv[1] == "exec"
    assert argv[argv.index("-m") + 1] == OTHER_CHATGPT
    assert argv[argv.index("-c") + 1] == 'model_reasoning_effort="low"'
    assert argv[strict:strict + len(CODEX_FLAGS)] == list(CODEX_FLAGS)
    assert (cwd, timeout) == (str(tmp_path), CHATGPT_SETTINGS.timeout_in_seconds)
    assert brain.model == brain.last.model == OTHER_CHATGPT and provider.brain().model == DEFAULT_CHATGPT


def test_automatic_selection_keeps_each_subscription_default(tmp_path: Path) -> None:
    providers = {account: provider_for(account, FakeRunner(FakeProcess()), tmp_path)
                 for account in ("claude", "chatgpt")}
    assert _build("claude", None, choose=providers.get).model == DEFAULT_CLAUDE
    assert _build("chatgpt", None, choose=providers.get).model == DEFAULT_CHATGPT


class NativeBrain:
    cloud = True
    sees_content = True

    def __init__(self, model: str) -> None:
        self.model = model


def remember_models(folder: Path, account: str, models: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / discovery.CACHE_FILE).write_text(
        json.dumps({account: {"at": time.time(), "models": models}}), encoding="utf-8")


def test_a_selected_model_reaches_a_brain_that_accepts_one(tmp_path: Path) -> None:
    model = "claude-native-1"
    remember_models(tmp_path, "anthropic", [model])
    brain = NativeBrain("default")
    provider = SimpleNamespace(name="anthropic", brain=lambda: brain)

    built = _build("anthropic", model, choose=lambda account: provider, folder=tmp_path)

    assert built is brain and built.model == model


def test_selected_claude_provider_does_not_reuse_the_waiting_default_process(tmp_path: Path) -> None:
    waiting, selected = FakeProcess(lines=CLAUDE_EVENTS), FakeProcess(lines=CLAUDE_EVENTS)
    runner = SequentialRunner([waiting, selected])
    provider = provider_for("claude", runner, tmp_path)
    provider.warm()
    brain = _build("claude", HAIKU, choose=lambda account: provider)
    list(brain.plan("en", "run", None, []))

    assert runner.calls[0][0][runner.calls[0][0].index("--model") + 1] == DEFAULT_CLAUDE
    assert runner.calls[1][0][runner.calls[1][0].index("--model") + 1] == HAIKU
    assert waiting.sent == [] and selected.stopped is True and brain.last.model == HAIKU


def test_fallback_never_uses_the_primary_selected_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    policy = Policy(primary="claude", fallback="chatgpt", model=OTHER_CLAUDE)
    (tmp_path / "intelligence.json").write_text(json.dumps(asdict(policy)))
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", "claude")
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    registry = {account: provider_for(account, FakeRunner(FakeProcess()), tmp_path)
                for account in ("claude", "chatgpt")}
    stop = StopFlag()
    live = SimpleNamespace(ex=SimpleNamespace(dry_run=True, stop=stop), session=SimpleNamespace(reader=object()),
                           revision=Revision(stop), cloud=None, plans=None, measurement=None,
                           _tell_looked=lambda app, is_surface: None, _tell_checking=lambda is_checking: None)
    connection = Connection(live, tmp_path, lambda message: None, choose=registry.get)
    connection.refresh()

    dispatch = connection.live.cloud.brain
    assert dispatch.primary.model == OTHER_CLAUDE and dispatch.controls.backup().model == DEFAULT_CHATGPT


@pytest.mark.parametrize(("account", "selected", "provider"), [
    ("claude", "", StubProvider("claude")), ("claude", 7, StubProvider("claude")),
    ("claude", " " + OTHER_CLAUDE, StubProvider("claude")), ("claude", FOREIGN_CHATGPT, StubProvider("claude")),
    ("unsupported", OTHER_CLAUDE, UNSUPPORTED_PROVIDER), ("key", MODELS["key"][1], UNSUPPORTED_PROVIDER),
])
def test_an_invalid_selection_is_rejected_before_building_the_provider(
        account: str, selected: object, provider: object) -> None:
    with pytest.raises(BrainError):
        _build(account, selected, choose=lambda name: provider)
