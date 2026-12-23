"""The native Claude account (AnthropicBrain) under Dispatch gets what the chat accounts get.

Fakes only: an httpx MockTransport stands in for the network and the snapshots are built by hand
(AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.completions import CUT_REPLY
from runtime.conversation import Conversation
from runtime.errors import BrainError
from runtime.intelligence.budget import Allowance
from runtime.intelligence.connection import Connection
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.intelligence.request import takes_picture
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain
from runtime.providers.anthropic import AnthropicBrain
from runtime.safety import StopFlag
from tests.planning.test_live_connection import FakeLive, FakeProvider

PICTURE = "data:image/jpeg;base64,QUJD"
BEGIN = ('event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":5,'
         '"output_tokens":1}}}\n\n')


def messages_stream(*lines: str, stop_reason: str = "end_turn") -> str:
    events = [BEGIN]
    for line in lines:
        events.append('event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
                      '"delta":{"type":"text_delta","text":' + json.dumps(line) + "}}\n\n")
    events.append('event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":'
                  + json.dumps(stop_reason) + '},"usage":{"output_tokens":2}}\n\n')
    events.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')

    return "".join(events)


def surface_window() -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": "com.example.app"}, window="Board",
                    elements=[
                        Element(1, "AXImage", "canvas", "", frame=[0.0, 0.0, 800.0, 600.0], in_web=True),
                        Element(2, "AXGroup", "group", "", frame=[10.0, 10.0, 100.0, 40.0], in_web=True),
                        Element(3, "AXButton", "button", "Undo", frame=[700.0, 10.0, 60.0, 30.0], in_web=True),
                    ])


class Recorder:
    def __init__(self, response_text: str) -> None:
        self.text = response_text
        self.bodies: list[dict[str, object]] = []
        self.brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.brain.log_usage = False

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))

        return httpx.Response(200, text=self.text)


class Harness:
    def __init__(self, folder: Path, response_text: str, policy: Policy = Policy(),
                 current: Callable[[], bool] = lambda: True) -> None:
        self.recorder = Recorder(response_text)
        self.measurement = Measurement(Store(folder / "usage.sqlite3"))
        self.allowance = Allowance(folder / "budget.sqlite3", lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
        controls = Controls(policy, self.allowance, self.measurement, current)
        self.dispatch = VisualDispatch(self.recorder.brain, controls)

    def close(self) -> None:
        self.measurement.close()
        self.recorder.brain.http.close()


def refuse(request: httpx.Request) -> httpx.Response:
    raise AssertionError("unexpected network request")


class TextOnly:
    cloud = True
    sees_content = True

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        return iter(())


def test_connection_wraps_a_picture_capable_native_brain_in_the_visual_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AIRFLOW_CLOUD", "1")
    monkeypatch.setenv("AIRFLOW_PLANNER", "anthropic")
    monkeypatch.setenv("AIRFLOW_PLANS", str(tmp_path / "plans.json"))
    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(refuse)))
    live = FakeLive()
    warnings: list[str] = []
    connection = Connection(live, tmp_path, warnings.append, choose=lambda account: FakeProvider(lambda: brain))
    try:
        connection.refresh()
        assert warnings == []
        assert isinstance(live.cloud.brain, VisualDispatch)
        assert live.cloud.brain.primary is brain
    finally:
        brain.http.close()


def test_picture_capability_is_read_from_the_plan_signature() -> None:
    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(refuse)))
    try:
        assert takes_picture(brain) is True
        assert takes_picture(TextOnly()) is False
    finally:
        brain.http.close()


def test_a_picture_is_forwarded_to_the_native_brain(tmp_path: Path) -> None:
    harness = Harness(tmp_path, messages_stream("done\n"))
    try:
        actions = [action.line() for action in
                   harness.dispatch.plan("en", "run", None, [], picture=PICTURE, system="instructions")]
    finally:
        harness.close()

    body = harness.recorder.bodies[0]
    content = body["messages"][-1]["content"]
    assert actions == ["done"]
    assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                      "data": "QUJD"}}
    assert body["system"][0]["text"] == "instructions"


def test_the_conversation_is_forwarded_to_the_native_brain(tmp_path: Path) -> None:
    harness = Harness(tmp_path, messages_stream("done\n"))
    try:
        list(harness.dispatch.plan("en", "run", None, [], conversation=Conversation("instructions")))
    finally:
        harness.close()

    body = harness.recorder.bodies[0]
    assert body["system"][0]["text"] == "instructions"
    assert [message["role"] for message in body["messages"]] == ["user"]


def test_a_reply_cut_before_any_whole_line_raises_like_the_chat_path(tmp_path: Path) -> None:
    harness = Harness(tmp_path, messages_stream("press #2", stop_reason="max_tokens"))
    try:
        with pytest.raises(BrainError) as raised:
            list(harness.dispatch.plan("en", "run", None, [], system="instructions"))
    finally:
        harness.close()

    assert str(raised.value) == f"anthropic: {CUT_REPLY}"


def test_a_reply_cut_after_a_whole_line_keeps_it(tmp_path: Path) -> None:
    harness = Harness(tmp_path, messages_stream("done\n", "press #2", stop_reason="max_tokens"))
    try:
        actions = [action.line() for action in
                   harness.dispatch.plan("en", "run", None, [], system="instructions")]
    finally:
        harness.close()

    assert actions == ["done"]
    assert harness.dispatch.last.cut is True
    assert "unfinished line not run" in harness.dispatch.last.errors


def test_the_native_brain_records_the_same_pictured_projection_as_the_chat_brain(tmp_path: Path) -> None:
    harness = Harness(tmp_path, messages_stream("done\n"))
    chat = ChatBrain("local", base_url="http://127.0.0.1")
    chat.http.close()
    chat.http = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text='data: [DONE]\n\n')))
    chat.log_usage = False
    try:
        list(harness.recorder.brain.plan("en", "draw", surface_window(), [], picture=PICTURE, system="instructions"))
        list(chat.plan("en", "draw", surface_window(), [], picture=PICTURE, system="instructions"))
    finally:
        chat.http.close()
        harness.close()

    native = harness.recorder.brain.last
    assert (native.elements_sent, native.elements_dropped) == (chat.last.elements_sent, chat.last.elements_dropped)
    assert native.elements_dropped > 0


def test_the_guard_stops_the_native_brain_before_it_keeps_a_partial_reply(tmp_path: Path) -> None:
    stop = StopFlag()
    conversation = Conversation("instructions")
    harness = Harness(tmp_path, messages_stream("press #1\n", "press #2\n"), current=lambda: not stop.is_set())
    stream = harness.dispatch.plan("en", "run", None, [], conversation=conversation)
    assert next(stream).line() == "press #1"
    stop.set()
    try:
        with pytest.raises(BrainError):
            next(stream)
    finally:
        harness.close()

    assert [message["role"] for message in conversation.messages] == ["system", "user"]


def test_a_native_call_counts_its_tokens_against_the_monthly_limit(tmp_path: Path) -> None:
    policy = Policy(limit_cents=100)
    harness = Harness(tmp_path, messages_stream("done\n"), policy=policy)
    try:
        list(harness.dispatch.plan("en", "run", None, [], system="instructions"))
    finally:
        harness.close()

    with sqlite3.connect(harness.allowance.path) as database:
        spent, pending, incomplete = database.execute("SELECT usd, pending, incomplete FROM allowance").fetchone()
    assert 0.0 < spent < 0.01 and (pending, incomplete) == (0, 0)
    assert harness.allowance.reserve(policy)
