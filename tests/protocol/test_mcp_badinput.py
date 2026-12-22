import io
import json

import pytest

from runtime.mcp import wire
from runtime.mcp.server import Server
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_harness import FakeFacade

DEEPER_THAN_ANY_PARSER = 200_000


def ping(identifier: int) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": identifier, "method": "ping"}).encode() + b"\n"


def serve(raw: bytes) -> list[dict]:
    reader = wire.utf8_lines(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8"))
    writer = io.StringIO()
    Server(build_tools(FakeFacade()), reader, writer).serve()

    return [json.loads(line) for line in writer.getvalue().splitlines()]


@pytest.mark.parametrize("line", [
    b'{"jsonrpc":"2.0","id":2,"method":"\xff"}',
    b"\xc3",
    b"[" * DEEPER_THAN_ANY_PARSER,
    b'{"a":' * DEEPER_THAN_ANY_PARSER,
])
def test_a_line_that_cannot_be_read_is_a_parse_error_and_the_server_keeps_serving(line: bytes) -> None:
    answers = serve(ping(1) + line + b"\n" + ping(3))

    assert [answer["id"] for answer in answers] == [1, None, 3]
    assert answers[1]["error"]["code"] == wire.PARSE_ERROR


def test_text_outside_ascii_is_still_read_as_utf8() -> None:
    line = '{"jsonrpc":"2.0","id":1,"method":"abrí 😀"}\n'.encode()

    message = wire.read_message(wire.utf8_lines(io.TextIOWrapper(io.BytesIO(line), encoding="latin-1")))

    assert message is not None
    assert message.method == "abrí 😀"
