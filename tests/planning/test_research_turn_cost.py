from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.noteproof import NoteProof
from runtime.planner import ChatBrain
from runtime.researchnote import ResearchNote
from tests.planning.test_adaptive import is_judge_request
from tests.planning.test_researchnote_session import (
    CHROME_APP,
    COMMANDS,
    CONTENT,
    FULL_NOTE,
    NOTES_APP,
    PAGE_TEXT,
    PAGE_URL,
    TITLE,
    Reader,
    ResearchSession,
)

MODEL = "deepseek/deepseek-v4.1-flash-1214"
SETTLE_SECONDS = 0.35
MODEL_CALLS = 4
TOTAL_PUMP_MS = 700.0


class RecordingReader(Reader):
    def __init__(self, page_text: str, model_calls: list[dict[str, object]]) -> None:
        super().__init__(page_text)
        self.model_calls = model_calls
        self.pumps: list[float] = []
        self.pumps_by_round: dict[int, list[float]] = {}

    def pump(self, seconds: float) -> None:
        self.pumps.append(seconds)
        self.pumps_by_round.setdefault(len(self.model_calls), []).append(seconds)


def stream_reply(text: str) -> str:
    events = [
        {"choices": [{"delta": {"content": text}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n"


def notes_snapshot(body: str = "") -> Snapshot:
    element = Element(1, "AXTextArea", "textarea", "Note", focused=True, value=body[:80], handle="editor")
    return Snapshot(app=dict(NOTES_APP), window="Notes", elements=[element])


def verifies_note_proof(body: str) -> bool:
    proof_reader = Reader("")
    proof = NoteProof()
    if not proof.prepare(proof_reader, notes_snapshot(), body):
        return False
    proof_reader.editor_text = body
    return proof.verifies(proof_reader, notes_snapshot(body))


def request_messages(body: dict[str, object]) -> list[dict[str, object]]:
    messages = body["messages"]
    assert isinstance(messages, list)
    return messages


def request_text(body: dict[str, object]) -> str:
    return "\n".join(str(message.get("content", "")) for message in request_messages(body))


def positive_pumps(reader: RecordingReader, round_index: int) -> list[float]:
    return [seconds for seconds in reader.pumps_by_round.get(round_index, []) if seconds > 0]


def assert_cached_prefix(bodies: list[dict[str, object]]) -> None:
    messages = [request_messages(body) for body in bodies]
    for earlier, later in zip(messages, messages[1:]):
        assert len(later) > len(earlier)
        assert later[:len(earlier)] == earlier


@pytest.mark.parametrize(("lang", "transcript"), COMMANDS)
def test_research_note_turn_cost_is_bounded_and_exactly_verified(
    tmp_path: Path, lang: str, transcript: str
) -> None:
    source = f"{TITLE[lang]}\n{PAGE_TEXT[lang]}"
    replies = [
        'open_app "Notes"\n',
        "read\n",
        'open_app "Notes"\n',
        f'type "{FULL_NOTE[lang]}"\n',
    ]
    bodies: list[dict[str, object]] = []
    reader = RecordingReader(source, bodies)

    def respond(request: httpx.Request) -> httpx.Response:
        if is_judge_request(request):
            return httpx.Response(503)

        index = len(bodies)
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=stream_reply(replies[index]))

    brain = ChatBrain("openrouter", model=MODEL, base_url="https://openrouter.ai/api/v1",
                      api_key="fake", routing="default")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True)
    dispatch = VisualDispatch(brain, controls)
    session = ResearchSession(dispatch, reader)
    session.settle_s = SETTLE_SECONDS
    try:
        report = session.handle(transcript, lang)
    finally:
        measurement.close()
        brain.http.close()

    expected_note = FULL_NOTE[lang].replace("\\n", "\n")
    note_lines = expected_note.splitlines()
    correction = ResearchNote(lang, transcript).retry(
        Action("open_app", text="Notes"), Snapshot(app=dict(CHROME_APP))
    )
    after_correction = request_text(bodies[1])
    after_read = request_text(bodies[2])
    assert report.finished and not report.error
    assert len(bodies) == report.cloud_calls == len(report.brain_calls) == MODEL_CALLS
    assert correction in after_correction and correction not in request_text(bodies[0])
    assert TITLE[lang] in after_read and PAGE_TEXT[lang] in after_read
    assert_cached_prefix(bodies)
    assert len([action for action in session.hands.ran if action.verb == "type"]) == 1
    assert [action.verb for action in session.hands.ran] == ["open_app", "type"]
    assert reader.editor_text == expected_note
    assert verifies_note_proof(reader.editor_text)
    assert note_lines[0] == TITLE[lang]
    assert all(line in source for line in note_lines[:-1])
    assert note_lines[-1].endswith(PAGE_URL) and CONTENT[lang] in expected_note
    assert positive_pumps(reader, 1) == []
    assert positive_pumps(reader, 2) == []
    assert positive_pumps(reader, 3) == [SETTLE_SECONDS]
    assert positive_pumps(reader, 4) == [SETTLE_SECONDS]
    assert round(sum(reader.pumps) * 1000, 1) == TOTAL_PUMP_MS
