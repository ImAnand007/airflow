from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.planner import BrainError, Call
from runtime.providers.catalogue import settings_for
from runtime.providers.chatgpt import ChatGptProvider
from runtime.providers.claude import ClaudeProvider

from tests.support.providers_fakes import FakeProcess, FakeRunner, installed_only


def _plan(account: str, events: list[dict[str, object]], folder: Path, *, warm: bool = False) -> Call:
    process = FakeProcess(lines=[json.dumps(event) for event in events])
    settings = settings_for(account)
    program = ClaudeProvider if account == "claude" else ChatGptProvider
    provider = program(settings, which=installed_only(settings.binary), runner=FakeRunner(process),
                       cwd=str(folder), sees_content=True)
    if warm:
        provider.warm()
    brain = provider.brain()

    list(brain.plan("en", "run", None, []))

    return brain.last


CODEX_DONE = {"type": "item.completed", "item": {"id": "a", "type": "agent_message", "text": "done\n"}}
CLAUDE_DONE = {"type": "stream_event", "event": {"type": "content_block_delta",
                                                "delta": {"type": "text_delta", "text": "done\n"}}}


def test_codex_counts_cache_and_reasoning_inside_input_and_output(tmp_path: Path) -> None:
    usage = {"input_tokens": 120, "cached_input_tokens": 50, "output_tokens": 16, "reasoning_output_tokens": 3}
    call = _plan("chatgpt", [CODEX_DONE, {"type": "turn.completed", "usage": usage}], tmp_path)

    assert call.usage_reported
    assert (call.prompt_tokens, call.cached_tokens, call.completion_tokens) == (120, 50, 16)
    assert call.reasoning_tokens == 3 and call.cost_usd is None
    assert call.ms_first_token is not None and call.ms_first_token <= call.ms_total


@pytest.mark.parametrize("warm", [True, False])
def test_claude_usage_is_cumulative_and_input_includes_reads_and_writes(warm: bool, tmp_path: Path) -> None:
    usage = {"input_tokens": 7, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 20, "output_tokens": 1}
    events = [
        {"type": "stream_event", "event": {"type": "message_start", "message": {"usage": usage}}},
        CLAUDE_DONE,
        {"type": "stream_event", "event": {"type": "message_delta", "usage": {"output_tokens": 6}}},
        {"type": "stream_event", "event": {"type": "message_stop"}},
        {"type": "result", "usage": {**usage, "output_tokens": 9}, "total_cost_usd": 1.5},
    ]

    call = _plan("claude", events, tmp_path, warm=warm)

    assert call.usage_reported
    assert (call.prompt_tokens, call.cached_tokens, call.completion_tokens) == (37, 20, 6 if warm else 9)
    assert call.cost_usd is None and call.ms_first_token is not None


@pytest.mark.parametrize("usage", [None, [], {}, {"input_tokens": True}, {"output_tokens": -1, "input_tokens": 7}])
def test_invalid_subscription_usage_does_not_count_as_zero(usage: object, tmp_path: Path) -> None:
    call = _plan("chatgpt", [CODEX_DONE, {"type": "turn.completed", "usage": usage}], tmp_path)

    assert not call.usage_reported and call.cost_usd is None


@pytest.mark.parametrize("account, event, status", [
    ("claude", {"type": "result", "is_error": True, "error": "authentication_failed"}, 401),
    ("chatgpt", {"type": "turn.failed", "error": {"code": "usage_limit_reached", "message": "secret"}}, 429),
])
def test_service_failures_have_safe_status_codes(
        account: str, event: dict[str, object], status: int, tmp_path: Path) -> None:
    with pytest.raises(BrainError) as failure:
        _plan(account, [event], tmp_path)

    assert failure.value.status_code == status
    assert "secret" not in str(failure.value)
