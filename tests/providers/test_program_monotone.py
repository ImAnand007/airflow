from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.planner import BrainError, Call
from runtime.providers.catalogue import ProgramSettings
from runtime.providers.chatgpt import (
    MAX_TRACKED_MESSAGES,
    ChatGptParser,
    ChatGptProvider,
)

from tests.support.providers_fakes import FakeProcess, FakeRunner, installed_only

CODEX_SETTINGS = ProgramSettings(binary="codex", model="gpt-reserve", effort="low", timeout_in_seconds=60.0)


def codex_item(kind: str, text: str, item_id: str = "message") -> str:
    return json.dumps({"type": kind, "item": {"id": item_id, "type": "agent_message", "text": text}})


def codex_plan(lines: list[str], tmp_path) -> Iterator[Action]:
    process = FakeProcess(lines=lines)
    provider = ChatGptProvider(CODEX_SETTINGS, which=installed_only("codex"), runner=FakeRunner(process),
                               cwd=str(tmp_path), sees_content=True)
    return provider.brain().plan("en", "run", None, [])


def test_a_rewritten_codex_message_fails_closed_without_repeating_actions(tmp_path):
    sentinel = "key cmd+SECRET"
    plan = codex_plan([codex_item("item.updated", "key cmd+n\n"),
                       codex_item("item.completed", sentinel + "\n")], tmp_path)

    first = next(plan)

    assert first.line() == "key cmd+n"
    with pytest.raises(BrainError) as raised:
        next(plan)
    assert str(raised.value) == "codex sent an inconsistent message"
    assert sentinel not in str(raised.value)


def test_a_codex_message_that_shrinks_after_streaming_fails_closed(tmp_path):
    plan = codex_plan([codex_item("item.updated", "press #3\ndone\n"),
                       codex_item("item.completed", "done\n")], tmp_path)

    seen = []
    with pytest.raises(BrainError):
        for action in plan:
            seen.append(action.line())

    assert seen == ["press #3", "done"]


def test_a_codex_message_that_rewrites_earlier_lines_fails_closed():
    parser = ChatGptParser(Call())

    assert parser.feed(codex_item("item.updated", "press #3\nkey cmd+n\n")) == "press #3\nkey cmd+n\n"
    with pytest.raises(BrainError) as raised:
        parser.feed(codex_item("item.completed", "press #3\nkey cmd+a\n"))

    assert str(raised.value) == "codex sent an inconsistent message"


def test_an_identical_codex_completion_is_accepted_without_a_duplicate_action(tmp_path):
    plan = codex_plan([codex_item("item.updated", "press #3\n"),
                       codex_item("item.completed", "press #3\n")], tmp_path)

    actions = [action.line() for action in plan]

    assert actions == ["press #3"]


def test_a_codex_completion_with_the_remaining_suffix_emits_only_the_suffix(tmp_path):
    plan = codex_plan([codex_item("item.updated", "press #3\n"),
                       codex_item("item.completed", "press #3\ndone\n")], tmp_path)

    actions = [action.line() for action in plan]

    assert actions == ["press #3", "done"]


def test_replayed_codex_updates_do_not_grow_state_or_repeat_actions():
    lines = [codex_item("item.updated", "press #3\n") for _ in range(100)]
    lines.append(codex_item("item.completed", "press #3\n"))
    parser = ChatGptParser(Call())

    deltas = [parser.feed(line) for line in lines]

    assert deltas == ["press #3\n"] + [""] * 100
    assert len(parser._seen) == 1


def test_the_codex_parser_bounds_distinct_message_state_and_fails_closed():
    parser = ChatGptParser(Call())
    for index in range(MAX_TRACKED_MESSAGES):
        parser.feed(codex_item("item.updated", "press #3\n", item_id=f"message-{index}"))

    with pytest.raises(BrainError) as raised:
        parser.feed(codex_item("item.completed", "done\n", item_id="SECRET-ID"))

    assert str(raised.value) == "codex sent too many messages"
    assert "SECRET-ID" not in str(raised.value)
    assert len(parser._seen) == MAX_TRACKED_MESSAGES
