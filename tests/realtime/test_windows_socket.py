from __future__ import annotations

import ssl
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from runtime.host import websocket
from runtime.host.windows import socket as windows_socket

ROOT = Path(__file__).resolve().parent.parent.parent
URL = "wss://example.test/realtime?model=test"
HEADERS = {"Authorization": "Bearer test-key", "X-Extra": "1"}
KEY = "test-key"


class FakeConnection:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.pending: list[object] = []
        self.closed = 0
        self.calls = 0
        self.is_blocking_send = False
        self.is_blocking_receive = False
        self.release = threading.Event()
        self.receive_started = threading.Event()
        self.send_error: BaseException | None = None
        self.receive_error: BaseException | None = None
        self.close_error: BaseException | None = None

    def send(self, text: str) -> None:
        if self.is_blocking_send:
            self.release.wait(2.0)
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(text)

    def recv(self, timeout: float | None = None) -> object:
        self.calls += 1
        self.receive_started.set()
        if self.is_blocking_receive:
            self.release.wait(2.0)
            raise ConnectionError(f"closed {KEY}")
        if self.receive_error is not None:
            raise self.receive_error
        if self.pending:
            return self.pending.pop(0)
        raise TimeoutError("empty")

    def close(self) -> None:
        self.closed += 1
        self.release.set()
        if self.close_error is not None:
            raise self.close_error


def _connector_class(connection: FakeConnection, calls: list, error: BaseException | None = None) -> type:
    class Connector:
        def __init__(self, url: str, **kwargs: object) -> None:
            calls.append((url, kwargs))

        def connect(self) -> FakeConnection:
            if error is not None:
                raise error
            return connection

    return Connector


def _open(connection: FakeConnection | None = None,
          error: BaseException | None = None) -> tuple[windows_socket.Socket, FakeConnection, list]:
    connection = connection or FakeConnection()
    calls: list = []
    opened = windows_socket.open_with_connector(_connector_class(connection, calls, error), URL, HEADERS)
    return opened, connection, calls


def test_the_platform_opener_selects_the_windows_transport() -> None:
    assert websocket._opener("win32") is windows_socket.open_socket
    assert websocket._opener("darwin") is not windows_socket.open_socket


def test_importing_the_windows_socket_loads_no_websockets_client() -> None:
    code = "import sys; import runtime.host.windows.socket; assert 'websockets' not in sys.modules, 'websockets'"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("url", ["ws://example.test/realtime", "http://example.test", "wss://[bad", "", 7])
def test_open_requires_a_secure_wss_url(url: object) -> None:
    calls: list = []

    with pytest.raises(OSError) as raised:
        windows_socket.open_with_connector(_connector_class(FakeConnection(), calls), url, HEADERS)

    assert str(raised.value) == windows_socket.INSECURE_URL_MESSAGE
    assert calls == []


def test_open_uses_strict_tls_without_proxy_or_cookies() -> None:
    _, _, calls = _open()
    url, kwargs = calls[0]

    assert url == URL
    assert kwargs["additional_headers"] == HEADERS
    assert kwargs["max_size"] == websocket.MAXIMUM_MESSAGE_BYTES
    assert kwargs["proxy"] is None
    assert kwargs["open_timeout"] == windows_socket.OPEN_TIMEOUT_SECONDS
    assert kwargs["close_timeout"] == windows_socket.CLOSE_TIMEOUT_SECONDS
    assert kwargs["logger"].disabled is True

    context = kwargs["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert (context.check_hostname, context.verify_mode, context.minimum_version) == (
        True, ssl.CERT_REQUIRED, ssl.TLSVersion.TLSv1_2)


def test_open_refuses_to_follow_a_redirect() -> None:
    connector_types: list[type] = []

    class Connector:
        def __init__(self, url: str, **kwargs: object) -> None:
            connector_types.append(type(self))

        def connect(self) -> FakeConnection:
            return FakeConnection()

    windows_socket.open_with_connector(Connector, URL, HEADERS)
    redirect = OSError("redirect")

    assert connector_types[0](URL).process_redirect(redirect) is redirect


def _assert_open_fails_closed(open_callable: Callable[[], object]) -> None:
    with pytest.raises(OSError) as raised:
        open_callable()

    assert str(raised.value) == websocket.OPEN_FAILED
    assert raised.value.__cause__ is None
    assert KEY not in str(raised.value)


def test_open_wraps_a_failure_without_leaking_the_key() -> None:
    failure = OSError(f"boom {HEADERS['Authorization']} {URL}")

    class Connector:
        def __init__(self, url: str, **kwargs: object) -> None:
            raise failure

    _assert_open_fails_closed(lambda: _open(error=failure))
    _assert_open_fails_closed(lambda: windows_socket.open_with_connector(Connector, URL, HEADERS))


def test_send_writes_text_through_the_connection() -> None:
    socket, connection, _ = _open()

    socket.send("hola", 1.0)

    assert connection.sent == ["hola"]


@pytest.mark.parametrize(("text", "message"), [
    (7, websocket.INVALID_MESSAGE),
    ("\ud800", websocket.INVALID_UTF8),
    ("a" * (websocket.MAXIMUM_MESSAGE_BYTES + 1), websocket.MESSAGE_TOO_LARGE),
])
def test_send_rejects_a_message_that_is_not_bounded_utf8_text(text: object, message: str) -> None:
    socket, connection, _ = _open()

    with pytest.raises(OSError) as raised:
        socket.send(text, 1.0)

    assert str(raised.value) == message
    assert connection.sent == []


def test_send_raises_timeout_when_the_connection_stalls() -> None:
    connection = FakeConnection()
    connection.is_blocking_send = True
    socket, _, _ = _open(connection)

    with pytest.raises(TimeoutError) as raised:
        socket.send("hola", 0.05)

    assert str(raised.value) == websocket.SEND_TIMEOUT
    connection.release.set()


@pytest.mark.parametrize(("field", "operation", "message"), [
    ("send_error", lambda socket: socket.send("hola", 1.0), websocket.SEND_FAILED),
    ("receive_error", lambda socket: socket.receive(1.0), websocket.RECEIVE_FAILED),
    ("close_error", lambda socket: socket.close(), websocket.CLOSE_FAILED),
])
def test_a_connection_failure_is_wrapped_without_leaking_secrets(
    field: str, operation: Callable[[windows_socket.Socket], None], message: str,
) -> None:
    connection = FakeConnection()
    setattr(connection, field, OSError(f"boom {KEY}"))
    socket, _, _ = _open(connection)

    with pytest.raises(OSError) as raised:
        operation(socket)

    assert str(raised.value) == message


def test_send_after_close_is_refused() -> None:
    socket, _, _ = _open()
    socket.close()

    with pytest.raises(OSError) as raised:
        socket.send("hola", 1.0)

    assert str(raised.value) == websocket.CLOSED


@pytest.mark.parametrize("message", ["hola che", "hola che".encode()])
def test_receive_decodes_text_and_strict_utf8_binary(message: object) -> None:
    connection = FakeConnection()
    connection.pending.append(message)
    socket, _, _ = _open(connection)

    assert socket.receive(1.0) == "hola che"


@pytest.mark.parametrize("data", [b"\xff", b"\xc3", b"\xed\xa0\x80"])
def test_receive_rejects_invalid_utf8_binary(data: bytes) -> None:
    connection = FakeConnection()
    connection.pending.append(data)
    socket, _, _ = _open(connection)

    with pytest.raises(OSError) as raised:
        socket.receive(1.0)

    assert str(raised.value) == websocket.INVALID_UTF8


def test_receive_enforces_the_one_mebibyte_message_limit() -> None:
    connection = FakeConnection()
    exact = "a" * websocket.MAXIMUM_MESSAGE_BYTES
    connection.pending.extend([exact, b"a" * (websocket.MAXIMUM_MESSAGE_BYTES + 1)])
    socket, _, _ = _open(connection)

    assert socket.receive(1.0) == exact
    with pytest.raises(OSError) as raised:
        socket.receive(1.0)

    assert str(raised.value) == websocket.MESSAGE_TOO_LARGE


def test_receive_timeout_keeps_the_pending_message_for_the_next_poll() -> None:
    connection = FakeConnection()
    connection.pending.append("hola")
    connection.receive_error = TimeoutError("empty")
    socket, _, _ = _open(connection)

    with pytest.raises(TimeoutError) as raised:
        socket.receive(0.0)
    assert str(raised.value) == websocket.RECEIVE_TIMEOUT

    connection.receive_error = None
    assert socket.receive(1.0) == "hola"
    assert connection.calls == 2


def test_close_is_idempotent_and_closes_the_connection_once() -> None:
    socket, connection, _ = _open()

    socket.close()
    socket.close()

    assert connection.closed == 1


def test_close_unblocks_a_pending_receive() -> None:
    connection = FakeConnection()
    connection.is_blocking_receive = True
    socket, _, _ = _open(connection)
    errors: list[BaseException] = []

    def wait_for_message() -> None:
        try:
            socket.receive(2.0)
        except BaseException as error:  # noqa: BLE001  the test records whatever reaches the caller
            errors.append(error)

    waiter = threading.Thread(target=wait_for_message)
    waiter.start()
    assert connection.receive_started.wait(1.0)

    socket.close()
    waiter.join(2.0)

    assert not waiter.is_alive()
    assert str(errors[0]) == websocket.CLOSED
