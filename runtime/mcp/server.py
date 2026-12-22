from __future__ import annotations

import queue
import threading
from collections.abc import Iterable
from typing import IO

from ..version import CORE_VERSION
from . import wire
from .cancellation import CancellationMark
from .tools import STOP_TOOL, ToolTable, tool_name

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "freefall"
IMMEDIATE_METHODS = ("ping",)
JOIN_TIMEOUT_IN_SECONDS = 5.0


class Server:
    def __init__(self, tools: ToolTable, reader: Iterable[str], writer: IO[str],
                 error_writer: IO[str] | None = None) -> None:
        self._tools = tools
        self._lines = iter(reader)
        self._writer = writer
        self._error_writer = error_writer
        self._write_lock = threading.Lock()
        self._requests: queue.Queue = queue.Queue()
        self._worker = threading.Thread(target=self._work, name="freefall-mcp-requests", daemon=True)

    def serve(self) -> int:
        """Answer requests until the input ends."""
        self._worker.start()
        try:
            self._read_until_end()
        finally:
            self._requests.put(None)
            self._worker.join(JOIN_TIMEOUT_IN_SECONDS)
        return 0

    def _read_until_end(self) -> None:
        while True:
            try:
                message = wire.read_message(self._lines)
            except wire.RpcError as error:
                self._send(wire.failure(None, error))
                continue
            if message is None:
                return
            if message.is_notification:
                continue
            if self._answers_instantly(message):
                self._answer(message)
                continue
            self._requests.put((message, self._tools.arrive()))

    def _work(self) -> None:
        while True:
            request = self._requests.get()
            if request is None:
                return
            self._answer(*request)

    def _answers_instantly(self, message: wire.Message) -> bool:
        """Whether this request must not queue behind a running task.

        One request runs at a time on the worker; the stop is answered here instead, on the
        thread that reads, so it reaches a task while that task still holds the Mac without
        waiting for the lock the task holds.
        """
        if message.method in IMMEDIATE_METHODS:
            return True
        return message.method == "tools/call" and tool_name(message.parameters) == STOP_TOOL

    def _answer(self, message: wire.Message, arrival: CancellationMark | None = None) -> None:
        try:
            result = self._result_of(message, arrival)
        except wire.RpcError as error:
            self._send(wire.failure(message.identifier, error))
            return
        except Exception as error:  # noqa: BLE001  a handler that fails must not end the server
            self._log(f"a request failed: {type(error).__name__}")
            self._send(wire.failure(message.identifier, wire.RpcError(wire.INTERNAL_ERROR, type(error).__name__)))
            return

        self._send(wire.success(message.identifier, result))

    def _result_of(self, message: wire.Message, arrival: CancellationMark | None) -> object:
        if message.method == "initialize":
            return _initialize()
        if message.method == "ping":
            return {}
        if message.method == "tools/list":
            return {"tools": self._tools.descriptions()}
        if message.method == "tools/call":
            return self._tools.call(message.parameters, arrival)

        raise wire.RpcError(wire.METHOD_NOT_FOUND, f"unknown method: {message.method}")

    def _send(self, payload: dict) -> None:
        try:
            with self._write_lock:
                wire.write_message(self._writer, payload)
        except (BrokenPipeError, ValueError, OSError) as error:
            self._log(f"the message stream is closed: {type(error).__name__}")

    def _log(self, message: str) -> None:
        if self._error_writer is None:
            return
        try:
            print(message, file=self._error_writer, flush=True)
        except Exception:  # noqa: BLE001  a log that cannot be written must not stop the server
            return


def _initialize() -> dict:
    return {"protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": CORE_VERSION}}
