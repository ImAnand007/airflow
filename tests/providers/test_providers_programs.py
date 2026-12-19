from __future__ import annotations

import json
import os

import pytest

from runtime.planner import BrainError, system_prompt, user_message
from runtime.providers.catalogue import ProgramSettings
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider

from tests.support.providers_fakes import FakeProcess, FakeRunner, installed_only

HERE = os.path.dirname(os.path.dirname(__file__))
FIXTURES = os.path.join(HERE, "fixtures", "providers")
CLAUDE_SETTINGS = ProgramSettings(binary="claude", model="sonnet", effort="low", timeout_in_seconds=40.0)
CODEX_SETTINGS = ProgramSettings(binary="codex", model="gpt-reserve", effort="low", timeout_in_seconds=60.0)
PROMPT_SENTINEL = "SECRETCOMMANDXYZ"
FORBIDDEN_IN_SOURCE = ("credentials", "auth.json", "keychain", "oauth")


def fixture_lines(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as file:
        return [line for line in file.read().splitlines() if line.strip()]


def claude_delta(text):
    event = {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                               "delta": {"type": "text_delta", "text": text}}}
    return json.dumps(event)


def codex_item(kind, text, item_id="i"):
    return json.dumps({"type": kind, "item": {"id": item_id, "type": "agent_message", "text": text}})


def claude(runner, tmp_path, **kwargs):
    return ClaudeProvider(CLAUDE_SETTINGS, which=installed_only("claude"), runner=runner,
                          cwd=str(tmp_path), sees_content=True, **kwargs)


def codex(runner, tmp_path, **kwargs):
    return ChatGptProvider(CODEX_SETTINGS, which=installed_only("codex"), runner=runner,
                           cwd=str(tmp_path), sees_content=True, **kwargs)


# --- the streaming parse ---------------------------------------------------------------------

def test_the_claude_stream_fixture_becomes_action_lines(tmp_path):
    process = FakeProcess(lines=fixture_lines("claude_stream.jsonl"))
    brain = claude(FakeRunner(process), tmp_path).brain()

    actions = [action.line() for action in brain.plan("es", "andá", None, [])]

    assert actions[0] == "select all"
    assert actions[1] == 'type "la casa es muy grande"'
    assert "select_text \"muy\"" in actions and "key cmd+b" in actions and "done" in actions
    assert brain.last.ms_first_line is not None
    assert brain.last.ms_total >= brain.last.ms_first_line
    assert brain.last.text.startswith("select all")


def test_the_codex_events_fixture_becomes_action_lines(tmp_path):
    process = FakeProcess(lines=fixture_lines("codex_events.jsonl"))
    brain = codex(FakeRunner(process), tmp_path).brain()

    actions = [action.line() for action in brain.plan("es", "andá", None, [])]

    assert actions == ["select all", 'type "la casa es muy grande"', 'select_text "muy"',
                       "key cmd+b", "key cmd+s"]


def test_an_action_is_yielded_before_the_claude_stream_ends(tmp_path):
    process = FakeProcess(lines=[claude_delta("key cmd+n\n"), claude_delta("press #3\ndone\n")])
    plan = claude(FakeRunner(process), tmp_path).brain().plan("es", "andá", None, [])

    first = next(plan)

    assert first.line() == "key cmd+n"
    assert process.exhausted is False
    assert [action.line() for action in plan] == ["press #3", "done"]


def test_an_action_is_yielded_before_the_codex_stream_ends(tmp_path):
    process = FakeProcess(lines=[codex_item("item.updated", "key cmd+n\n"),
                                 codex_item("item.completed", "key cmd+n\ndone\n")])
    plan = codex(FakeRunner(process), tmp_path).brain().plan("es", "andá", None, [])

    first = next(plan)

    assert first.line() == "key cmd+n"
    assert process.exhausted is False
    assert [action.line() for action in plan] == ["done"]


def test_a_repeated_codex_message_is_not_read_twice(tmp_path):
    process = FakeProcess(lines=[codex_item("item.updated", "press #3\n"),
                                 codex_item("item.completed", "press #3\ndone\n")])
    brain = codex(FakeRunner(process), tmp_path).brain()

    actions = [action.line() for action in brain.plan("es", "andá", None, [])]

    assert actions == ["press #3", "done"]


# --- the argv --------------------------------------------------------------------------------

def test_the_claude_argv_is_pinned_and_strict_and_never_a_shell_string(tmp_path):
    process = FakeProcess(lines=[claude_delta("done\n")])
    runner = FakeRunner(process)
    transcript = 'type #3 "hola"\npress #4'

    list(claude(runner, tmp_path).brain().plan("es", transcript, None, []))

    argv = runner.calls[0][0]
    assert isinstance(argv, list) and all(isinstance(argument, str) for argument in argv)
    assert argv[0] == "/opt/bin/claude"
    assert argv[argv.index("-p") + 1] == user_message("es", transcript, None, [], values=True)
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--effort") + 1] == "low"
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert argv[argv.index("--system-prompt") + 1] == system_prompt()
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--no-session-persistence" in argv
    assert "--strict-mcp-config" in argv
    assert "--include-partial-messages" in argv
    assert "--input-format" not in argv
    assert runner.calls[0][1] == str(tmp_path)
    assert runner.calls[0][2] == 40.0


def test_the_codex_argv_pins_the_model_the_effort_and_our_instructions(tmp_path):
    process = FakeProcess(lines=fixture_lines("codex_events.jsonl"))
    runner = FakeRunner(process)
    transcript = 'press #3\nkey cmd+n'

    list(codex(runner, tmp_path).brain().plan("es", transcript, None, []))

    argv = runner.calls[0][0]
    assert argv[0] == "/opt/bin/codex"
    assert argv[1] == "exec"
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert argv[argv.index("-m") + 1] == "gpt-reserve"
    assert argv[argv.index("-c") + 1] == 'model_reasoning_effort="low"'
    assert 'instructions=' + json.dumps(system_prompt()) in argv
    assert "--json" in argv
    assert "--skip-git-repo-check" in argv and "--ephemeral" in argv
    assert argv[-1] == user_message("es", transcript, None, [], values=True)


# --- failures --------------------------------------------------------------------------------

def test_a_timeout_is_an_error_without_the_request(tmp_path):
    with pytest.raises(BrainError) as raised:
        list(claude(FakeRunner(FakeProcess(timeout=True)), tmp_path).brain().plan("es", PROMPT_SENTINEL, None, []))

    assert "40" in str(raised.value)
    assert PROMPT_SENTINEL not in str(raised.value)


def test_a_program_that_exits_with_an_error_is_closed_without_the_request(tmp_path):
    process = FakeProcess(returncode=2, stderr="boom")
    with pytest.raises(BrainError) as raised:
        list(codex(FakeRunner(process), tmp_path).brain().plan("es", PROMPT_SENTINEL, None, []))

    assert "chatgpt" in str(raised.value) and "2" in str(raised.value)
    assert "boom" not in str(raised.value)
    assert PROMPT_SENTINEL not in str(raised.value)


def test_program_stderr_never_appears_in_the_error(tmp_path):
    stderr = "SECRETSTDERR" + "x" * 300
    process = FakeProcess(returncode=1, stderr=stderr)
    with pytest.raises(BrainError) as raised:
        list(codex(FakeRunner(process), tmp_path).brain().plan("es", "andá", None, []))

    assert "1" in str(raised.value)
    assert "SECRETSTDERR" not in str(raised.value)
    assert "x" * 20 not in str(raised.value)


def test_an_empty_answer_is_an_error(tmp_path):
    with pytest.raises(BrainError):
        list(codex(FakeRunner(FakeProcess(lines=[])), tmp_path).brain().plan("es", "andá", None, []))


def test_a_codex_error_event_is_an_error_without_the_request(tmp_path):
    process = FakeProcess(lines=[json.dumps({"type": "error", "message": "boom " + PROMPT_SENTINEL})])
    with pytest.raises(BrainError) as raised:
        list(codex(FakeRunner(process), tmp_path).brain().plan("es", "andá", None, []))

    assert "codex failed" in str(raised.value)


def test_a_program_that_is_not_installed_is_refused():
    settings = CLAUDE_SETTINGS
    with pytest.raises(BrainError):
        ClaudeProvider(settings, which=installed_only(), runner=FakeRunner(FakeProcess())).brain()
    with pytest.raises(BrainError):
        ChatGptProvider(CODEX_SETTINGS, which=installed_only(), runner=FakeRunner(FakeProcess())).brain()


# --- what the source may never name ----------------------------------------------------------

def test_the_provider_sources_never_name_a_credential_or_a_config_folder():
    folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "runtime", "providers")
    for name in os.listdir(folder):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as file:
            source = file.read()
        for forbidden in FORBIDDEN_IN_SOURCE:
            assert forbidden not in source, f"{name} names {forbidden}"


def test_the_real_runner_never_uses_a_shell():
    folder = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "runtime", "providers")
    with open(os.path.join(folder, "process.py"), encoding="utf-8") as file:
        source = file.read()

    assert "shell=False" in source
    assert "shell=True" not in source
