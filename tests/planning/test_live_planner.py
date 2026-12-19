from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime import me
from runtime.actions import Action
from runtime.conversation import Conversation
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls
from runtime.intelligence.live import LiveConversation, LivePlanner
from runtime.intelligence.policy import Policy
from runtime.metrics import Event
from runtime.planner import PROVIDERS, BrainError, Call
from runtime.revision import Revision


class FakeMeasurement:
    def __init__(self) -> None:
        self.sent_count = 0
        self.events: list[Event] = []

    def sent(self) -> None:
        self.sent_count += 1

    def model(self, event: Event) -> None:
        self.events.append(event)


class FakePrimary:
    def __init__(self, provider: str = "gemini", base_url: str = PROVIDERS["gemini"]["base_url"],
                 api_key: str = "fake-key", sees_content: bool = True) -> None:
        self.provider = provider
        self.base_url = base_url
        self.api_key = api_key
        self.sees_content = sees_content
        self.cloud = True
        self.last = Call()

    def warm(self) -> None:
        raise AssertionError("LivePlanner must not warm the primary")

    def plan(self, *args: object, **kwargs: object) -> Iterator[Action]:
        raise AssertionError("LivePlanner must not post a chat request")


class FakeSocket:
    def __init__(self, replies: list[str] | None = None, failure: Exception | None = None) -> None:
        self.replies = list(replies or ["done\n"])
        self.failure = failure
        self.sent: list[str] = []
        self.pending: list[str] = []
        self.closed = False
        self.on_reply: Callable[[], None] | None = None

    def send(self, text: str, timeout: float) -> None:
        self.sent.append(text)
        message = json.loads(text)
        kind = message["event_type"]
        if kind == "interaction.create":
            self.pending.append(json.dumps({"event_type": "interaction.created"}))
        elif kind in ("input", "function_result"):
            turn = (message["content"][0]["text"].split()[-1] if kind == "input"
                    else message["result"]["turn_id"])
            line = self.replies.pop(0).rstrip("\n") if self.replies else "done"
            self.pending.append(json.dumps({
                "event_type": "function_call", "call_id": str(len(self.sent)), "name": "propose_action",
                "arguments": {"line": line, "turn_id": turn},
            }))

    def receive(self, timeout: float) -> str:
        if self.failure is not None:
            raise self.failure
        message = self.pending.pop(0)
        if self.on_reply is not None and "function_call" in message:
            self.on_reply()
        return message

    def close(self) -> None:
        self.closed = True

    @property
    def transcript(self) -> str:
        return "\n".join(self.sent)


class Connector:
    def __init__(self, replies: list[str] | None = None, failure: Exception | None = None) -> None:
        self.replies = list(replies or ["done\n"])
        self.failure = failure
        self.keys: list[str] = []
        self.sockets: list[FakeSocket] = []

    def __call__(self, api_key: str) -> FakeSocket:
        self.keys.append(api_key)
        socket = FakeSocket(self.replies, self.failure)
        self.sockets.append(socket)
        return socket

    @property
    def socket(self) -> FakeSocket:
        return self.sockets[-1]


def make_controls(tmp_path: Path, policy: Policy | None = None, current: Callable[[], bool] | None = None,
                  backup: Callable[[], object] | None = None,
                  revision: Revision | None = None) -> tuple[Controls, FakeMeasurement]:
    measurement = FakeMeasurement()
    chosen = policy if policy is not None else Policy(primary="gemini", gemini_live=True)
    controls = Controls(chosen, Allowance(tmp_path / "usage.sqlite3"), measurement,
                        current or (lambda: True), backup, revision)
    return controls, measurement


def make_planner(tmp_path: Path, replies: list[str] | None = None,
                 current: Callable[[], bool] | None = None) -> tuple[LivePlanner, Connector, FakeMeasurement]:
    connector = Connector(replies)
    controls, measurement = make_controls(tmp_path, current=current)
    return LivePlanner(FakePrimary(), controls, connector), connector, measurement


@pytest.mark.parametrize("case", ["provider", "endpoint", "key", "primary", "disabled", "model", "limit",
                                  "fallback", "backup"])
def test_live_planner_fails_closed_unless_explicitly_enabled(tmp_path: Path, case: str) -> None:
    primary = FakePrimary()
    policy = Policy(primary="gemini", gemini_live=True)
    backup = None
    if case == "provider":
        primary = FakePrimary(provider="openrouter")
    elif case == "endpoint":
        primary = FakePrimary(base_url="https://example.test/v1")
    elif case == "key":
        primary.api_key = ""
    elif case == "primary":
        policy = replace(policy, primary="key")
    elif case == "disabled":
        policy = replace(policy, gemini_live=False)
    elif case == "model":
        policy = replace(policy, model="gemini-3.1-flash-lite")
    elif case == "limit":
        policy = replace(policy, limit_cents=100)
    elif case == "fallback":
        policy = replace(policy, fallback="key")
    elif case == "backup":
        backup = lambda: primary

    controls, _ = make_controls(tmp_path, policy, backup=backup)
    connector = Connector()

    with pytest.raises(BrainError):
        LivePlanner(primary, controls, connector)

    assert connector.sockets == []


def test_live_planner_exposes_gemini_live_identity_and_never_calls_chat(tmp_path: Path) -> None:
    connector = Connector()
    controls, measurement = make_controls(tmp_path)
    planner = LivePlanner(FakePrimary(), controls, connector)

    parameters = inspect.signature(LivePlanner.plan).parameters
    planner.warm()

    assert "picture" not in parameters and "system" not in parameters
    assert planner.cloud is True and planner.sees_content is True
    assert planner.model == "gemini-live-1" and planner.vault is None
    assert isinstance(planner.last, Call)
    assert connector.keys == []
    actions = list(planner.plan("en", "press it", None, []))
    assert [action.line() for action in actions] == ["done"]
    assert connector.keys == ["fake-key"]
    assert connector.socket.closed is True
    assert measurement.sent_count == 1


def test_live_planner_forwards_only_the_latest_round_and_answers_the_conversation(tmp_path: Path) -> None:
    planner, connector, measurement = make_planner(tmp_path, replies=["press #1\n", "done\n"])
    conversation = planner.new_conversation()

    first = list(planner.plan("en", "press the purple button", None, [], conversation=conversation))
    second = list(planner.plan("en", "press the purple button", None, ["press #1"], conversation=conversation))

    assert isinstance(conversation, LiveConversation) and isinstance(conversation, Conversation)
    assert [action.line() for action in first] == ["press #1"]
    assert [action.line() for action in second] == ["done"]
    assert len(connector.sockets) == 1 and connector.socket.closed is False
    assert sum("press the purple button" in text for text in connector.socket.sent) == 1
    assistants = [message["content"] for message in conversation.messages if message["role"] == "assistant"]
    assert assistants == ["press #1", "done"]
    assert measurement.sent_count == 2
    assert [(event.kind, event.provider, event.model, event.outcome) for event in measurement.events] == [
        ("model", "gemini", "gemini-live-1", "ok"),
        ("model", "gemini", "gemini-live-1", "ok"),
    ]
    assert all(event.cost_usd is None and event.input_tokens is None for event in measurement.events)
    assert all(event.duration_ms is not None for event in measurement.events)
    assert planner.last.cost_usd is None and planner.last.usage_reported is False
    assert planner.last.ms_total is not None and planner.last.ms_first_line is not None
    conversation.reset()


def test_live_planner_redacts_vault_values_before_forwarding(tmp_path: Path) -> None:
    planner, connector, _ = make_planner(tmp_path)
    planner.vault = me.Vault(profile_data={"email": "ada.privacy@example.com"}, secrets=["hunter2-secret"])

    actions = list(planner.plan("en", "email ada.privacy@example.com with hunter2-secret", None, []))

    sent = connector.socket.transcript
    assert [action.line() for action in actions] == ["done"]
    assert "ada.privacy@example.com" not in sent and "hunter2-secret" not in sent
    assert "{me.email}" in sent and "{secret.1}" in sent
    assert connector.socket.closed is True


def test_abort_closes_and_discards_the_task_exchange(tmp_path: Path) -> None:
    allowed = [True]
    planner, connector, measurement = make_planner(tmp_path, replies=["press #1\n", "done\n"],
                                                    current=lambda: allowed[0])
    conversation = planner.new_conversation()
    assert [action.line() for action in
            planner.plan("en", "press it", None, [], conversation=conversation)] == ["press #1"]
    socket = connector.socket
    socket.on_reply = lambda: allowed.__setitem__(0, False)

    with pytest.raises(BrainError):
        list(planner.plan("en", "press it", None, ["press #1"], conversation=conversation))

    assert socket.closed is True
    assert measurement.events[-1].outcome in ("interrupted", "error")
    with pytest.raises(BrainError):
        list(planner.plan("en", "press it", None, ["press #1"], conversation=conversation))
    assert len(connector.sockets) == 1


def test_reset_closes_only_its_task_exchange_and_restores_the_conversation(tmp_path: Path) -> None:
    planner, connector, _ = make_planner(tmp_path, replies=["press #1\n", "press #1\n", "done\n"])
    first = planner.new_conversation()
    second = planner.new_conversation()

    assert [action.line() for action in
            planner.plan("en", "press it", None, [], conversation=first)] == ["press #1"]
    assert [action.line() for action in
            planner.plan("en", "press it", None, [], conversation=second)] == ["press #1"]
    first_socket, second_socket = connector.sockets
    assert first_socket is not second_socket
    assert first_socket.closed is False and second_socket.closed is False
    first.reset()

    assert first_socket.closed is True and second_socket.closed is False
    assert len(first.messages) == 1 and first.messages[0]["role"] == "system"
    assert first.rounds == 0
    assert [action.line() for action in
            planner.plan("en", "press it", None, [], conversation=first)] == ["press #1"]
    assert len(connector.sockets) == 3 and "press it" in connector.socket.transcript
    first.reset()
    second.reset()


def test_revision_change_aborts_before_opening_a_socket(tmp_path: Path) -> None:
    revision = Revision()
    controls, measurement = make_controls(tmp_path, revision=revision)
    connector = Connector()
    planner = LivePlanner(FakePrimary(), controls, connector)
    conversation = planner.new_conversation()
    revision.change()

    with pytest.raises(BrainError):
        list(planner.plan("en", "press it", None, [], conversation=conversation))

    assert connector.sockets == []
    assert measurement.events == []


def test_failures_are_sanitised_closed_and_measured(tmp_path: Path) -> None:
    controls, measurement = make_controls(tmp_path)

    def refuse(api_key: str) -> FakeSocket:
        raise OSError(f"socket failed for {api_key} on private words")

    planner = LivePlanner(FakePrimary(), controls, refuse)
    with pytest.raises(BrainError) as caught:
        list(planner.plan("en", "private words", None, []))
    assert "fake-key" not in str(caught.value) and "private words" not in str(caught.value)
    assert measurement.sent_count == 1 and measurement.events[-1].outcome == "error"

    connector = Connector(failure=OSError("socket failure"))
    controls, measurement = make_controls(tmp_path)
    planner = LivePlanner(FakePrimary(), controls, connector)
    with pytest.raises(BrainError):
        list(planner.plan("en", "press it", None, []))
    assert connector.socket.closed is True
    assert measurement.sent_count == 1 and measurement.events[-1].outcome == "error"
