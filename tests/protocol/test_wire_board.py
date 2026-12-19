import json
from pathlib import Path

import pytest

from runtime import wire
from runtime.safety import Risk
from runtime.server import WireConfirmer

ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMA = json.loads((ROOT / "protocol" / "freefall-protocol.v1.json").read_text(encoding="utf-8"))


def test_board_is_a_known_risk_without_changing_the_existing_risks() -> None:
    assert wire.RISKS == ("send", "delete", "pay", "credentials", "terminal", "install", "model", "board")


def test_the_board_risk_keeps_the_confirm_request_schema() -> None:
    definition = SCHEMA["$defs"]["confirm_request"]

    assert definition["properties"]["risk"]["enum"] == list(wire.RISKS)
    assert definition["required"] == ["v", "type", "id", "question", "risk", "timeout_s"]


def test_a_wire_confirmer_carries_a_board_question_and_its_reply() -> None:
    records: list[object] = []
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)

    confirmer = WireConfirmer(send, timeout=2.0)
    accepted = confirmer.ask("Confirm the action on square e4?", Risk("board", "e4"), "en")

    requests = [record for record in records if isinstance(record, wire.ConfirmRequest)]
    closed = [record for record in records if isinstance(record, wire.ConfirmClosed)]

    assert accepted is True
    assert len(requests) == 1
    assert requests[0].question == "Confirm the action on square e4?"
    assert requests[0].risk == "board"
    assert requests[0].timeout_s == 2.0
    assert wire.decode(wire.encode(requests[0])) == requests[0]
    assert closed == [wire.ConfirmClosed(requests[0].id, "answered")]
    assert wire.decode(wire.encode(closed[0])) == closed[0]


@pytest.mark.parametrize("missing", ["id", "question", "risk", "timeout_s"])
def test_a_board_confirm_request_still_requires_its_mandatory_fields(missing: str) -> None:
    record = {
        "v": 1,
        "type": "confirm_request",
        "id": "c-1",
        "question": "Confirm the action on square e4?",
        "risk": "board",
        "timeout_s": 30,
    }
    record.pop(missing)

    with pytest.raises(wire.WireError):
        wire.decode(json.dumps(record))
