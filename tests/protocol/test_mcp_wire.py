import io

import pytest

from runtime.mcp import wire


def test_a_request_reads_its_identifier_method_and_parameters() -> None:
    message = wire.decode('{"jsonrpc":"2.0","id":7,"method":"tools/list","params":{"a":1}}')

    assert message == wire.Message(identifier=7, is_notification=False, method="tools/list", parameters={"a": 1})


def test_a_message_without_an_identifier_is_a_notification() -> None:
    message = wire.decode('{"jsonrpc":"2.0","method":"notifications/initialized"}')

    assert message is not None
    assert message.is_notification is True
    assert message.identifier is None


def test_an_identifier_of_zero_is_kept() -> None:
    message = wire.decode('{"jsonrpc":"2.0","id":0,"method":"ping"}')

    assert message.identifier == 0
    assert message.is_notification is False


def test_a_null_identifier_is_still_a_request() -> None:
    message = wire.decode('{"jsonrpc":"2.0","id":null,"method":"ping"}')

    assert message.is_notification is False
    assert message.identifier is None


def test_read_message_skips_blank_lines_and_stops_at_the_end() -> None:
    reader = iter(["\n", "   \n", '{"jsonrpc":"2.0","id":1,"method":"ping"}\n'])

    message = wire.read_message(reader)

    assert message.method == "ping"
    assert wire.read_message(reader) is None


def test_a_line_that_is_not_json_is_a_parse_error() -> None:
    with pytest.raises(wire.RpcError) as raised:
        wire.decode("{not json")

    assert raised.value.code == wire.PARSE_ERROR


def test_a_message_over_the_size_limit_is_a_parse_error() -> None:
    line = '{"jsonrpc":"2.0","id":1,"method":"x","params":"' + "x" * wire.MAX_MESSAGE_BYTES + '"}'

    with pytest.raises(wire.RpcError) as raised:
        wire.decode(line)

    assert raised.value.code == wire.PARSE_ERROR


@pytest.mark.parametrize("text", ["[1,2]", '"x"', "42"])
def test_a_message_that_is_not_an_object_is_invalid(text: str) -> None:
    with pytest.raises(wire.RpcError) as raised:
        wire.decode(text)

    assert raised.value.code == wire.INVALID_REQUEST


@pytest.mark.parametrize("raw", [
    '{"id":1,"method":"ping"}',
    '{"jsonrpc":"1.0","id":1,"method":"ping"}',
    '{"jsonrpc":"2.0","id":1}',
    '{"jsonrpc":"2.0","id":1,"method":""}',
    '{"jsonrpc":"2.0","id":1,"method":42}',
])
def test_a_malformed_message_is_invalid(raw: str) -> None:
    with pytest.raises(wire.RpcError) as raised:
        wire.decode(raw)

    assert raised.value.code == wire.INVALID_REQUEST


@pytest.mark.parametrize("identifier", ['[1]', '{"a":1}', "true"])
def test_an_identifier_of_an_unexpected_type_is_invalid(identifier: str) -> None:
    with pytest.raises(wire.RpcError) as raised:
        wire.decode('{"jsonrpc":"2.0","id":' + identifier + ',"method":"ping"}')

    assert raised.value.code == wire.INVALID_REQUEST


@pytest.mark.parametrize("params", ["1", '"x"', "true"])
def test_parameters_that_are_neither_an_object_nor_an_array_are_invalid(params: str) -> None:
    with pytest.raises(wire.RpcError) as raised:
        wire.decode('{"jsonrpc":"2.0","id":1,"method":"ping","params":' + params + "}")

    assert raised.value.code == wire.INVALID_PARAMS


def test_an_array_of_parameters_is_accepted() -> None:
    message = wire.decode('{"jsonrpc":"2.0","id":1,"method":"m","params":[1,2]}')

    assert message.parameters == [1, 2]


def test_success_and_failure_build_the_response_shapes() -> None:
    assert wire.success(3, {"ok": True}) == {"jsonrpc": "2.0", "id": 3, "result": {"ok": True}}
    assert wire.failure(None, wire.RpcError(wire.METHOD_NOT_FOUND, "no")) == {
        "jsonrpc": "2.0", "id": None, "error": {"code": wire.METHOD_NOT_FOUND, "message": "no"}}


def test_write_message_writes_one_line_and_flushes() -> None:
    writer = io.StringIO()

    wire.write_message(writer, wire.success(1, {}))

    assert writer.getvalue() == '{"jsonrpc":"2.0","id":1,"result":{}}\n'
