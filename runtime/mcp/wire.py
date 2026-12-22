from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from io import TextIOWrapper
from typing import IO

MAX_MESSAGE_BYTES = 1024 * 1024
JSONRPC_VERSION = "2.0"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class RpcError(ValueError):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_object(self) -> dict:
        """This error as the JSON-RPC error object."""
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class Message:
    identifier: object
    is_notification: bool
    method: str
    parameters: object = None


def utf8_lines(stream: TextIOWrapper) -> TextIOWrapper:
    """Read a stream as UTF-8 so that bytes that are not spoil only their own line, which `decode` rejects."""
    stream.reconfigure(encoding="utf-8", errors="surrogateescape")

    return stream


def read_message(reader: Iterable[str]) -> Message | None:
    """Read one newline-delimited message; None when the input has ended.

    Args:
        reader: An iterator of lines, such as a text stream; blank lines are skipped.

    Returns:
        The validated message, or None at the end of the input.

    Raises:
        RpcError: when a line is too large or is not a valid JSON-RPC message.
    """
    for line in reader:
        text = line.strip("\r\n")
        if not text.strip():
            continue
        return decode(text)

    return None


def decode(text: str) -> Message:
    """One line of JSON as a request or a notification."""
    try:
        size_in_bytes = len(text.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise RpcError(PARSE_ERROR, "the message is not UTF-8") from error

    if size_in_bytes > MAX_MESSAGE_BYTES:
        raise RpcError(PARSE_ERROR, f"a message is at most {MAX_MESSAGE_BYTES} bytes")

    try:
        raw = json.loads(text)
    except ValueError as error:
        raise RpcError(PARSE_ERROR, "the message is not JSON") from error
    except RecursionError as error:
        raise RpcError(PARSE_ERROR, "the message is nested too deeply") from error

    if not isinstance(raw, dict):
        raise RpcError(INVALID_REQUEST, "a message must be a JSON object")

    return _validate(raw)


def _validate(raw: dict) -> Message:
    if raw.get("jsonrpc") != JSONRPC_VERSION:
        raise RpcError(INVALID_REQUEST, 'a message needs "jsonrpc": "2.0"')

    method = raw.get("method")
    if not isinstance(method, str) or not method:
        raise RpcError(INVALID_REQUEST, 'a message needs a string "method"')

    parameters = raw.get("params")
    if parameters is not None and not isinstance(parameters, (dict, list)):
        raise RpcError(INVALID_PARAMS, '"params" must be an object or an array')

    has_identifier = "id" in raw
    identifier = raw.get("id")
    if has_identifier and not _is_identifier(identifier):
        raise RpcError(INVALID_REQUEST, '"id" must be a string, a number or null')

    return Message(identifier=identifier, is_notification=not has_identifier,
                   method=method, parameters=parameters)


def _is_identifier(value: object) -> bool:
    if value is None or isinstance(value, str):
        return True

    return isinstance(value, (int, float)) and not isinstance(value, bool)


def success(identifier: object, result: object) -> dict:
    """A response carrying a result."""
    return {"jsonrpc": JSONRPC_VERSION, "id": identifier, "result": result}


def failure(identifier: object, error: RpcError) -> dict:
    """A response carrying an error."""
    return {"jsonrpc": JSONRPC_VERSION, "id": identifier, "error": error.as_object()}


def write_message(writer: IO[str], payload: dict) -> None:
    """Write one message as a line of JSON and flush it."""
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    writer.write(_whole_characters(line) + "\n")
    writer.flush()


def _whole_characters(text: str) -> str:
    """The text with surrogate pairs joined and any half left alone replaced, since UTF-8 cannot carry one."""
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
