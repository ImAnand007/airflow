from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable

import pytest

from runtime.planner import BrainError
from runtime.providers.live_exchange import LiveExchange, LiveInterrupted

SYSTEM = "planner instructions"


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
    def __call__(self) -> float:
        return self.now


class FakeSocket:
    def __init__(self, events: list[str | BaseException] | None = None, clock: FakeClock | None = None) -> None:
        self.events = deque(events or [])
        self.clock = clock
        self.sent: list[dict[str, object]] = []
        self.timeouts: list[float] = []
        self.closed, self.close_count = False, 0
        self.send_error = self.receive_error = None
    def send(self, text: str, timeout: float) -> None:
        self.sent.append(json.loads(text))
        self.timeouts.append(timeout)
        if self.send_error is not None:
            raise self.send_error
    def receive(self, timeout: float) -> str:
        self.timeouts.append(timeout)
        if self.receive_error is not None:
            raise self.receive_error
        if not self.events:
            if self.clock is not None:
                self.clock.now += timeout
            raise TimeoutError
        event = self.events.popleft()
        if isinstance(event, BaseException):
            raise event
        return event
    def close(self) -> None:
        self.closed = True
        self.close_count += 1


def event(event_type: str, **fields: object) -> str:
    return json.dumps({"event_type": event_type, **fields})


def call(line: object, call_id: str = "call-1", turn_id: object = "abcdef01",
         name: str = "propose_action", arguments: object = None) -> str:
    arguments = {"line": line, "turn_id": turn_id} if arguments is None else arguments
    return event("function_call", name=name, call_id=call_id, arguments=arguments)


def exchange(socket: FakeSocket, current: bool | Callable[[], bool] = True,
             clock: Callable[[], float] | None = None,
             next_id: Callable[[], str] | None = None) -> LiveExchange:
    checker = current if callable(current) else (lambda: current)
    return LiveExchange(socket, checker, clock or FakeClock(), next_id or (lambda: "abcdef01"))


def test_first_turn_creates_the_interaction_and_returns_the_tool_action() -> None:
    socket = FakeSocket([event("interaction.created"), call('open_app "Notes"')])
    content = "<input_data>\nopen notes\n</input_data>"

    action = exchange(socket).next_action(SYSTEM, content)

    assert action.line() == 'open_app "Notes"'
    create, input_event = socket.sent
    assert create["event_type"] == "interaction.create"
    assert create["model"] == "gemini-live-1"
    assert create["store"] is False
    assert create["system_instruction"].startswith(SYSTEM)
    assert "propose_action" in str(create["system_instruction"])
    assert create["generation_config"] == {"thinking_level": "low"}
    assert create["tools"] == [{
        "type": "function",
        "name": "propose_action",
        "description": "Propose exactly one action line for the runtime to execute.",
        "parameters": {
            "type": "object",
            "properties": {"line": {"type": "string"}, "turn_id": {"type": "string"}},
            "required": ["line", "turn_id"],
        },
    }]
    assert input_event == {
        "event_type": "input",
        "content": [{"type": "text", "text": f"{content}\n\nTurn ID: abcdef01"}],
    }


def test_next_turn_sends_a_function_result_and_a_fresh_turn_id() -> None:
    ids = iter(["abcdef01", "23456789"])
    socket = FakeSocket([
        event("interaction.created"),
        call('open_app "Notes"', "call-1", "abcdef01"),
        call("done", "call-2", "23456789"),
    ])
    live = exchange(socket, next_id=ids.__next__)

    live.next_action(SYSTEM, "open notes")
    action = live.next_action(SYSTEM, "observed")

    assert action.line() == "done"
    assert [entry["event_type"] for entry in socket.sent] == [
        "interaction.create", "input", "function_result",
    ]
    assert socket.sent[1]["content"] == [{"type": "text", "text": "open notes\n\nTurn ID: abcdef01"}]
    assert socket.sent[-1] == {
        "event_type": "function_result",
        "name": "propose_action",
        "call_id": "call-1",
        "is_error": False,
        "result": {"observation": "observed", "turn_id": "23456789"},
    }


@pytest.mark.parametrize("benign", [
    event("output.audio.start"), event("output.audio.append"), event("output.audio.stop"),
    event("output.transcript.start"), event("output.transcript.delta"), event("output.transcript.stop"),
    event("step.start"), event("step.delta"), event("step.stop"), event("usage_update"),
    event("interaction.status_update", status="in_progress"),
    event("interaction.status_update", status="requires_action"),
    event("interaction.status_update", status="idle"),
])
def test_documented_benign_events_are_ignored_and_never_become_actions(benign: str) -> None:
    socket = FakeSocket([benign, event("interaction.created"), benign, call("done")])

    assert exchange(socket).next_action(SYSTEM, "open notes").line() == "done"


@pytest.mark.parametrize("rejected", [
    event("audio", data='open_app "Notes"'), event("transcript", text='open_app "Notes"'),
    event("output.interrupted"), event("interaction.requires_reconnection"),
    event("interaction.status_update", status="failed"),
    event("interaction.status_update", status="cancelled"),
    event("interaction.status_update", status="completed"),
    event("interaction.status_update", status="unknown"),
    event("interaction.status_update"), event("interaction.status_update", status=[]),
    event("step"), event("status"), event("transcripts"), event("kind"),
])
def test_unknown_or_failure_events_abort_and_close_the_socket(rejected: str) -> None:
    socket = FakeSocket([event("interaction.created"), rejected])

    with pytest.raises(BrainError):
        exchange(socket).next_action(SYSTEM, "open notes")

    assert socket.closed is True


@pytest.mark.parametrize("malformed", [
    call("", "call-1"), call("   ", "call-1"), call("# comment", "call-1"),
    call('open_app "Notes"\ndone', "call-1"), call('open_app "Notes"\rdone', "call-1"),
    call("not_a_verb", "call-1"), call("press #1 10 20", "call-1"),
    call("drag #1 1 2", "call-1"), call("look", "call-1"), call(123, "call-1"),
    call("not_a_verb", "call-1", turn_id="23456789"),
    call("done", "call-1", name="other"),
    call("done", "call-1", arguments={"line": "done", "extra": "x"}),
    call("done", "call-1", arguments={}),
    call("done", "call-1", arguments={"line": 1, "turn_id": "abcdef01"}),
    call("done", "call-1", arguments={"line": "done"}),
    call("done", "call-1", arguments={"turn_id": "abcdef01"}),
    call("done", "call-1", arguments={"line": "done", "turn_id": "23456789"}),
    call("done", "call-1", arguments={"line": "done", "turn_id": 1}),
    call("done", "call-1", arguments={"line": "done", "other": None}),
    call("done", "call-1", arguments="done"),
    call("done", ""), call("done", "x" * 129),
])
def test_invalid_function_calls_abort_and_close_the_socket(malformed: str) -> None:
    socket = FakeSocket([event("interaction.created"), malformed])

    with pytest.raises(BrainError) as raised:
        exchange(socket).next_action(SYSTEM, "open notes")

    assert type(raised.value) is BrainError
    assert socket.closed is True


@pytest.mark.parametrize("bad_id", ["", "abcdef0", "abcdef012", "ABCDEF01", "abcdef0g"])
def test_invalid_injected_turn_ids_abort_before_sending(bad_id: str) -> None:
    socket = FakeSocket([event("interaction.created")])
    with pytest.raises(BrainError):
        exchange(socket, next_id=lambda: bad_id).next_action(SYSTEM, "open notes")
    assert socket.closed is True


def test_a_duplicate_call_id_is_rejected() -> None:
    socket = FakeSocket([
        event("interaction.created"), call("done", "same", "abcdef01"),
        call("done", "same", "abcdef01"),
    ])
    live = exchange(socket)
    live.next_action(SYSTEM, "first")
    with pytest.raises(BrainError):
        live.next_action(SYSTEM, "second")
    assert socket.closed is True


def test_a_queued_stale_parallel_call_is_rejected() -> None:
    ids = iter(["abcdef01", "23456789"])
    socket = FakeSocket([
        event("interaction.created"), call("done", "call-1", "abcdef01"),
        call('open_app "Calculator"', "call-2", "abcdef01"),
    ])
    live = exchange(socket, next_id=ids.__next__)
    assert live.next_action(SYSTEM, "open notes").line() == "done"
    with pytest.raises(BrainError):
        live.next_action(SYSTEM, "observed")
    assert socket.closed is True


@pytest.mark.parametrize("events", [
    [event("error", detail="SECRET")],
    [event("interaction.created"), "not json"],
    [event("interaction.created"), "[]"],
    [event("interaction.created"), "{" + "x" * 70000 + "}"],
    [event("interaction.created"), *([event("usage_update")] * 65)],
])
def test_invalid_or_failing_events_are_sanitized_and_close_the_socket(events: list[str]) -> None:
    socket = FakeSocket(events)
    with pytest.raises(BrainError) as raised:
        exchange(socket).next_action(SYSTEM, "SECRET-REQUEST")
    assert str(raised.value) == "live exchange failed"
    assert "SECRET" not in str(raised.value)
    assert socket.closed is True


def test_a_stop_before_send_raises_live_interrupted_without_creating() -> None:
    socket = FakeSocket([event("interaction.created")])
    with pytest.raises(LiveInterrupted) as raised:
        exchange(socket, current=False).next_action(SYSTEM, "open notes")
    assert isinstance(raised.value, BrainError)
    assert "live exchange interrupted" in str(raised.value)
    assert [entry["event_type"] for entry in socket.sent] == ["interaction.cancel"]
    assert socket.closed is True


def test_a_stop_after_receive_raises_live_interrupted() -> None:
    states = iter([True, True, False])
    socket = FakeSocket([event("interaction.created"), call("done")])
    with pytest.raises(LiveInterrupted):
        exchange(socket, current=lambda: next(states, False)).next_action(SYSTEM, "open notes")
    assert socket.closed is True


def test_a_receive_timeout_polls_until_the_deadline() -> None:
    clock = FakeClock()
    socket = FakeSocket([], clock)
    with pytest.raises(BrainError) as raised:
        exchange(socket, clock=clock).next_action(SYSTEM, "open notes")
    assert str(raised.value) == "live exchange failed"
    assert socket.closed is True


def test_send_allows_a_long_handshake_bounded_by_the_remaining_deadline() -> None:
    socket = FakeSocket([event("interaction.created"), call("done")])
    exchange(socket).next_action(SYSTEM, "open notes")
    ticks = iter([0.0, 25.0])
    bounded = FakeSocket([event("interaction.created"), call("done")])
    exchange(bounded, clock=lambda: next(ticks, 25.0)).next_action(SYSTEM, "open notes")
    assert socket.timeouts[0] == 8.0
    assert bounded.timeouts[0] == 5.0


@pytest.mark.parametrize("failure", ["send", "receive"])
def test_socket_errors_are_sanitized_and_close_the_socket(failure: str) -> None:
    socket = FakeSocket([event("interaction.created")])
    if failure == "send":
        socket.send_error = OSError("SECRET-SEND")
    else:
        socket.receive_error = RuntimeError("SECRET-IO")
    with pytest.raises(BrainError) as raised:
        exchange(socket).next_action(SYSTEM, "SECRET-REQUEST")
    assert str(raised.value) == "live exchange failed"
    assert "SECRET" not in str(raised.value)
    assert socket.closed is True


@pytest.mark.parametrize("cancel_fails", [False, True])
def test_close_cancels_once_and_still_closes_when_cancel_fails(cancel_fails: bool) -> None:
    socket = FakeSocket()
    socket.send_error = OSError("cancel failed") if cancel_fails else None
    live = exchange(socket)
    live.close()
    live.close()
    assert [entry["event_type"] for entry in socket.sent] == ["interaction.cancel"]
    assert socket.close_count == 1
    assert socket.closed is True
    if not cancel_fails:
        assert socket.timeouts[0] <= 0.1
