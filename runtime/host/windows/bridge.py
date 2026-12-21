from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
from typing import Protocol

NATIVE_LIBRARY_NAME = "freefall_native.dll"
MAXIMUM_MESSAGE_BYTES = 64 * 1024 * 1024
STATUS_OK = 0


class _Reply(ctypes.Structure):
    _fields_ = [("data", ctypes.POINTER(ctypes.c_uint8)), ("length", ctypes.c_size_t)]


class Transport(Protocol):
    def call(self, operation: str, payload: dict[str, object]) -> object:
        """Send one operation with a JSON object payload and return its JSON result."""


class Library(Protocol):
    def call(self, operation: str, payload: bytes) -> tuple[int, bytes]:
        """Send one operation and return the native status and reply bytes."""


class Bridge:
    def __init__(self) -> None:
        self._native: Library | None = None
        self._load_lock = threading.Lock()

    def call(self, operation: str, payload: dict[str, object]) -> object:
        """Send `operation` with `payload` and return the decoded JSON result.

        Raises:
            OSError: The native library is unavailable, the call failed or the reply is not JSON.
        """
        request = encode_request(operation, payload)
        status, answer = self._library().call(operation, request)

        return decode_reply(status, answer)

    def _library(self) -> Library:
        with self._load_lock:
            if self._native is None:
                self._native = load_library(library_path())

            return self._native


class _CtypesLibrary:
    def __init__(self, path: str) -> None:
        library = ctypes.WinDLL(path)

        try:
            self._call = library.freefall_call
            self._free = library.freefall_reply_free
        except AttributeError as error:
            raise OSError("the native Freefall library has no entry points") from error

        self._call.restype = ctypes.c_int32
        self._call.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.POINTER(_Reply),
        ]

        self._free.restype = None
        self._free.argtypes = [ctypes.POINTER(_Reply)]

    def call(self, operation: str, payload: bytes) -> tuple[int, bytes]:
        operation_bytes = operation.encode("utf-8")
        reply = _Reply()

        status = self._call(
            operation_bytes, len(operation_bytes), payload, len(payload), ctypes.byref(reply)
        )

        if status != STATUS_OK:
            return status, b""

        try:
            if reply.length > MAXIMUM_MESSAGE_BYTES:
                raise OSError("the native reply is larger than the native message limit")

            answer = b"" if reply.length == 0 else ctypes.string_at(reply.data, reply.length)
        finally:
            self._free(ctypes.byref(reply))

        return STATUS_OK, answer


def library_path() -> str:
    """The native library path beside the interpreter, never the working directory."""
    executable = sys.executable

    if not executable or not os.path.isabs(executable):
        raise OSError("the native Freefall library needs an absolute interpreter path")

    return os.path.join(os.path.dirname(executable), NATIVE_LIBRARY_NAME)


def load_library(path: str) -> Library:
    """Load the native library at `path` for this platform.

    Args:
        path: Absolute path to the library beside the interpreter.

    Raises:
        OSError: The platform is not Windows, the path is relative or no library sits there.
    """
    if sys.platform != "win32":
        raise OSError("the native Freefall library is available on Windows only")

    if not os.path.isabs(path):
        raise OSError("the native Freefall library path must be absolute")

    if not os.path.isfile(path):
        raise OSError(f"the native Freefall library is missing at {path}")

    # An absolute path makes Windows search the library's own folder, never the working directory.
    return _CtypesLibrary(path)


def is_within_message_limit(operation_length: int, payload_length: int) -> bool:
    """Whether the operation and payload together fit the native message limit."""
    return operation_length + payload_length <= MAXIMUM_MESSAGE_BYTES


def encode_request(operation: str, payload: dict[str, object]) -> bytes:
    """Encode `payload` as the UTF-8 JSON object the native library receives."""
    request = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    if not is_within_message_limit(len(operation.encode("utf-8")), len(request)):
        raise OSError("the request is larger than the native message limit")

    return request


def decode_reply(status: int, answer: bytes) -> object:
    """Decode the native reply, raising OSError for a failed or malformed call."""
    if status != STATUS_OK:
        raise OSError(f"the native Freefall call failed with status {status}")

    if len(answer) > MAXIMUM_MESSAGE_BYTES:
        raise OSError("the native reply is larger than the native message limit")

    try:
        return json.loads(answer, parse_constant=_refuse_non_finite)
    except ValueError as error:
        raise OSError("the native Freefall reply is not valid JSON") from error


def _refuse_non_finite(token: str) -> object:
    raise ValueError(f"the native Freefall reply carries {token}")
