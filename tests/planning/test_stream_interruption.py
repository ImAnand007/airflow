from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from runtime.actions import Action
from runtime.conversation import Conversation
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Event
from runtime.planner import BrainError, ChatBrain
from runtime.providers.base import Brain
from runtime.revision import Revision
from runtime.safety import StopFlag

DONE = "data: [DONE]\n"


def sse(content: str) -> str:
    return "data: " + json.dumps({"choices": [{"delta": {"content": content}}]}) + "\n"


def usage(cost: str) -> str:
    return "data: " + json.dumps({"choices": [], "usage": {"cost": cost}}) + "\n"


class Recorder:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def record(self, event: Event) -> bool:
        """Keep an observation from the measurement writer."""
        self.events.append(event)
        return True


class Lines(httpx.SyncByteStream):
    def __init__(self, lines: list[str], on_line: Callable[[int], None] | None = None) -> None:
        self.lines, self.on_line = lines, on_line
        self.consumed: list[int] = []
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        for index, line in enumerate(self.lines):
            self.consumed.append(index)
            if self.on_line is not None:
                self.on_line(index)
            yield line.encode("utf-8")

    def close(self) -> None:
        self.closed = True


class FakeHttp:
    def __init__(self, responses: list[list[str]], on_line: Callable[[int], None] | None = None) -> None:
        self.responses, self.on_line = list(responses), on_line
        self.streams: list[Lines] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        stream = Lines(self.responses.pop(0), self.on_line if not self.streams else None)
        self.streams.append(stream)
        return httpx.Response(200, stream=stream)


class Harness:
    def __init__(
        self,
        path: Path,
        responses: list[list[str]],
        *,
        policy: Policy = Policy(),
        current: Callable[[], bool] = lambda: True,
        backup: Callable[[], Brain] | None = None,
        revision: Revision | None = None,
        on_line: Callable[[int], None] | None = None,
        provider: str = "gemini",
    ) -> None:
        self.recorder = Recorder()
        self.measurement = Measurement(self.recorder)
        self.allowance = Allowance(path / "budget.sqlite3", lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
        controls = Controls(policy, self.allowance, self.measurement, current, backup, revision)
        self.brain = ChatBrain(provider, api_key="fake")
        self.brain.log_usage = False
        self.brain.http.close()
        self.http = FakeHttp(responses, on_line)
        self.brain.http = httpx.Client(transport=httpx.MockTransport(self.http))
        self.dispatch = VisualDispatch(self.brain, controls)
        self._closed = False

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.measurement.close()
            self.brain.http.close()

    def outcomes(self) -> list[str]:
        self.close()
        return [event.outcome for event in self.recorder.events]

    def settlement(self) -> tuple[float, int, int]:
        self.close()
        with sqlite3.connect(self.allowance.path) as database:
            return database.execute("SELECT usd, pending, incomplete FROM allowance").fetchone()


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Callable[..., Harness]]:
    opened: list[Harness] = []

    def build(responses: list[list[str]], **options: object) -> Harness:
        item = Harness(tmp_path, responses, **options)
        opened.append(item)
        return item
    yield build

    for item in opened:
        item.close()


def unused_backup() -> Brain:
    raise AssertionError("an interrupted request must not use the backup")


def start(dispatch: VisualDispatch, conversation: Conversation | None = None) -> tuple[Iterator[Action], str]:
    stream = dispatch.plan("en", "request", None, [], conversation=conversation)
    return stream, next(stream).line()


@pytest.mark.parametrize("kind", ["stop", "disabled"])
def test_interruption_cuts_before_next_event_and_records_interrupted(
    harness: Callable[..., Harness], kind: str,
) -> None:
    stop = StopFlag()
    active = {"value": True}
    current = (lambda: not stop.is_set()) if kind == "stop" else (lambda: active["value"])
    h = harness([[sse("press #1\n"), sse("press #2\n"), DONE]], current=current)
    stream, line = start(h.dispatch)

    assert line == "press #1"
    if kind == "stop":
        stop.set()
    else:
        active["value"] = False
    with pytest.raises(BrainError) as failure:
        next(stream)

    assert str(failure.value) == "The active account changed"
    assert h.http.streams[0].consumed == [0]
    assert h.http.streams[0].closed
    assert h.outcomes() == ["interrupted"]


def test_changed_words_during_stream_cut_before_next_event_without_backup(harness: Callable[..., Harness]) -> None:
    revision = Revision()
    h = harness(
        [[sse("press #1\n"), sse("press #2\n"), DONE]],
        current=lambda: True,
        revision=revision,
        backup=unused_backup,
    )
    stream, line = start(h.dispatch)

    assert line == "press #1"
    revision.change()
    with pytest.raises(BrainError) as failure:
        next(stream)

    assert str(failure.value) == "The request changed"
    assert h.http.streams[0].consumed == [0]
    assert h.http.streams[0].closed
    assert h.outcomes() == ["interrupted"]


def test_interruption_before_the_first_action_never_retries_on_the_backup(harness: Callable[..., Harness]) -> None:
    stop = StopFlag()
    h = harness(
        [[sse("press #1\n"), DONE], [sse("done\n"), DONE]],
        current=lambda: not stop.is_set(),
        backup=unused_backup,
        on_line=lambda index: stop.set(),
    )
    stream = h.dispatch.plan("en", "request", None, [])

    with pytest.raises(BrainError):
        next(stream)

    assert len(h.http.streams) == 1
    assert h.http.streams[0].consumed == [0]
    assert h.outcomes() == ["interrupted"]


@pytest.mark.parametrize("lines", [
    [sse("press #1\n"), ": keepalive\n", 'data: {"choices":[{"delta":{"content":"press', sse("press #2\n"), DONE],
    [sse("press #1\npress #2\npress #3"), DONE],
])
def test_interruption_cuts_comment_partial_and_trailing_lines(
    harness: Callable[..., Harness], lines: list[str],
) -> None:
    stop = StopFlag()
    h = harness([lines], current=lambda: not stop.is_set())
    stream, line = start(h.dispatch)

    assert line == "press #1"
    stop.set()
    with pytest.raises(BrainError):
        next(stream)

    assert h.http.streams[0].consumed == [0]
    assert h.http.streams[0].closed
    assert h.dispatch.last.errors == []
    assert h.outcomes() == ["interrupted"]


def test_interrupted_text_is_not_persisted_in_a_conversation(harness: Callable[..., Harness]) -> None:
    stop = StopFlag()
    h = harness([[sse("press #1\npartial reply"), DONE]], current=lambda: not stop.is_set())
    conversation = Conversation("SYS")
    stream, line = start(h.dispatch, conversation)

    assert line == "press #1"
    stop.set()
    with pytest.raises(BrainError):
        next(stream)

    assert [message["role"] for message in conversation.messages] == ["system", "user"]
    assert "partial reply" not in str(conversation.messages)


def test_interruption_does_not_change_the_original_shared_brain(harness: Callable[..., Harness]) -> None:
    stop = StopFlag()
    h = harness([[sse("press #1\n"), DONE], [sse("done\n"), DONE]], current=lambda: not stop.is_set())
    stream, line = start(h.dispatch)

    assert line == "press #1"
    stop.set()
    with pytest.raises(BrainError):
        next(stream)

    assert h.brain.guard is None
    assert [action.line() for action in h.brain.plan("en", "next", None, [])] == ["done"]


@pytest.mark.parametrize(("provider", "lines", "cancel_at", "expected_usd", "incomplete", "has_room"), [
    ("groq", [sse("press #1\n"), sse("press #2\n"), sse("press #3\n"), DONE], 2, 0.0, 1, False),
    ("openrouter", [usage("0.0002"), sse("press #1\n"), DONE], 1, 0.0002, 0, True),
])
def test_interrupted_budget_settles_pending_and_fails_closed_when_charge_is_unknown(
    harness: Callable[..., Harness], provider: str, lines: list[str], cancel_at: int, expected_usd: float,
    incomplete: int, has_room: bool,
) -> None:
    stop = StopFlag()
    policy = Policy(limit_cents=100)
    h = harness(
        [lines],
        policy=policy,
        current=lambda: not stop.is_set(),
        on_line=lambda index: stop.set() if index == cancel_at else None,
        provider=provider,
    )
    stream = h.dispatch.plan("en", "request", None, [])

    with pytest.raises(BrainError):
        next(stream)

    assert h.outcomes() == ["interrupted"]
    usd, pending, settled_incomplete = h.settlement()
    assert usd == pytest.approx(expected_usd)
    assert (pending, settled_incomplete) == (0, incomplete)
    if has_room:
        assert h.allowance.reserve(policy) == "2026-12"
    else:
        with pytest.raises(BrainError):
            h.allowance.reserve(policy)


def test_cancellation_between_buffered_actions_never_yields_the_next_one(harness: Callable[..., Harness]) -> None:
    stop = StopFlag()
    h = harness(
        [[sse("press #1\npress #2\n"), DONE]],
        policy=Policy(limit_cents=100),
        current=lambda: not stop.is_set(),
    )
    stream, line = start(h.dispatch)

    assert line == "press #1"
    stop.set()
    with pytest.raises(BrainError):
        next(stream)

    assert h.http.streams[0].closed
    assert h.outcomes() == ["ok"]
