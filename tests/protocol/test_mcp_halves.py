import io
import json

import pytest

from runtime.mcp import wire
from runtime.mcp.facade import Observation
from runtime.mcp.names import OBSERVE_TOOL
from runtime.mcp.server import Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade


class ScreenFacade(FakeFacade):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def observe(self, include_picture: bool) -> Observation:
        return Observation(self.text)


def answer_received(answer: str) -> str:
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": OBSERVE_TOOL}}
    received = io.BytesIO()
    writer = io.TextIOWrapper(received, encoding="utf-8", newline="\n")
    Server(build_tools(ScreenFacade(answer)), [json.dumps(request)], writer).serve()

    return json.loads(received.getvalue().decode("utf-8"))["result"]["content"][0]["text"]


@pytest.mark.parametrize(("answer", "expected"), [
    ("cut \ud83d", "cut \ufffd"),
    ("\ude00 cut", "\ufffd cut"),
    ("\ud83d\ud83d\ude00", "\ufffd\U0001f600"),
])
def test_an_answer_with_half_a_character_is_sent_with_the_half_replaced(answer: str, expected: str) -> None:
    assert answer_received(answer) == expected


@pytest.mark.parametrize("answer", ["abrí", "\U0001f600", "\u2028\x00\ufeff\uffff", 'quote " and \\ud83d', ""])
def test_an_answer_of_whole_characters_is_sent_unchanged(answer: str) -> None:
    assert answer_received(answer) == answer


def test_a_message_of_whole_characters_is_written_byte_for_byte() -> None:
    writer = io.StringIO()

    wire.write_message(writer, {"text": "ñ \U0001f600 \ufeff"})

    assert writer.getvalue() == '{"text":"ñ \U0001f600 \ufeff"}\n'
