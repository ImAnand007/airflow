from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from runtime.host import websocket

ROOT = Path(__file__).resolve().parent.parent.parent
URL = "wss://example.test/realtime?model=test"
HEADERS = {"Authorization": "Bearer test-key", "X-Extra": "1"}


class _FakeObject:
    @classmethod
    def alloc(cls) -> _FakeObject:
        return cls()

    def init(self) -> _FakeObject:
        return self


def _request() -> SimpleNamespace:
    request = SimpleNamespace(url=None, headers={}, method=None)
    request.setHTTPMethod_ = lambda method: setattr(request, "method", method)
    request.setValue_forHTTPHeaderField_ = lambda value, field: request.headers.__setitem__(field, value)

    def initWithURL_(url: object) -> SimpleNamespace:
        request.url = url
        return request

    request.initWithURL_ = initWithURL_
    return request


class _FakeConfiguration:
    def __init__(self) -> None:
        self.settings: dict[str, object] = {}

    def __getattr__(self, name: str) -> object:
        return lambda value: self.settings.__setitem__(name.removeprefix("set").removesuffix("_"), value)


class _FakeTask:
    def __init__(self) -> None:
        self.maximum: int | None = None
        self.resumed = 0

    def setMaximumMessageSize_(self, size: int) -> None:
        self.maximum = size

    def resume(self) -> None:
        self.resumed += 1


class _FakeSession:
    def __init__(self) -> None:
        self.task = _FakeTask()
        self.request: object = None

    def webSocketTaskWithRequest_(self, request: object) -> _FakeTask:
        self.request = request
        return self.task


class _FakeFoundation:
    NSObject = _FakeObject
    NSHTTPCookieAcceptPolicyNever = 1
    NSURLRequestReloadIgnoringLocalCacheData = 4

    def __init__(self) -> None:
        self.configurations: list[_FakeConfiguration] = []
        self.sessions: list[_FakeSession] = []
        self.NSURL = SimpleNamespace(URLWithString_=lambda text: SimpleNamespace(text=text))
        self.NSMutableURLRequest = SimpleNamespace(alloc=_request)
        self.NSURLSessionConfiguration = SimpleNamespace(ephemeralSessionConfiguration=self._configuration)
        self.NSURLSession = SimpleNamespace(sessionWithConfiguration_delegate_delegateQueue_=self._session)
        self.NSURLSessionWebSocketMessage = SimpleNamespace(alloc=lambda: SimpleNamespace())

    def _configuration(self) -> _FakeConfiguration:
        configuration = _FakeConfiguration()
        self.configurations.append(configuration)
        return configuration

    def _session(self, configuration: object, delegate: object, queue: object) -> _FakeSession:
        session = _FakeSession()
        self.sessions.append(session)
        return session


def test_importing_websocket_loads_no_native_framework() -> None:
    code = ("import sys; import runtime.host.websocket; leaked = [name for name in "
            "('Foundation', 'objc', 'AppKit') if name in sys.modules]; assert not leaked, leaked")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout + result.stderr


def test_open_socket_takes_a_url_and_headers() -> None:
    parameters = list(inspect.signature(websocket.open_socket).parameters)

    assert parameters == ["url", "headers"]


def test_open_with_foundation_requests_the_given_url_and_headers() -> None:
    foundation = _FakeFoundation()

    websocket.open_with_foundation(foundation, URL, HEADERS)

    session = foundation.sessions[0]
    assert session.request.url.text == URL
    assert session.request.method == "GET"
    assert session.request.headers == HEADERS
    assert session.task.maximum == websocket.MAXIMUM_MESSAGE_BYTES
    assert session.task.resumed == 1


def test_open_with_foundation_uses_an_ephemeral_session_without_cookies_cache_or_credentials() -> None:
    foundation = _FakeFoundation()

    websocket.open_with_foundation(foundation, URL, HEADERS)

    assert foundation.configurations[0].settings == {
        "HTTPCookieStorage": None, "HTTPShouldSetCookies": False, "URLCache": None,
        "HTTPCookieAcceptPolicy": 1, "URLCredentialStorage": None, "RequestCachePolicy": 4,
    }


def test_the_redirect_delegate_rejects_http_redirects() -> None:
    completions: list[object] = []
    delegate_type = websocket._redirect_delegate_type(_FakeObject)
    delegate = delegate_type.alloc().init()

    delegate.URLSession_task_willPerformHTTPRedirection_newRequest_completionHandler_(
        None, None, None, _request(), completions.append)

    assert completions == [None]
