from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

from runtime import browsercommands, preferences
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.session import Report
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen

SAFARI = {"bundle_id": "com.apple.Safari", "name": "Safari", "pid": 7}
NOTES = {"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 7}
PUBLIC_URL = "https://example.org/"
PRIVATE_URL = "https://www.afip.gob.ar/"
TEXT = "open the thing"
BLOCKED = browsercommands.BLOCKED
MISSING_URL = browsercommands.MISSING_URL


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def opt_in(tmp_path) -> Iterator[str]:
    path = str(tmp_path / "settings.json")
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"browser_commands": True}, file)
    preferences.load(path)
    yield path
    preferences.reset()


class Ax:
    def __init__(self, url: str | None = None, *, fails: bool = False,
                 attributes: dict | None = None) -> None:
        self.url, self.fails, self.attributes = url, fails, attributes

    def app_element(self, pid: int) -> str:
        if self.fails:
            raise RuntimeError("accessibility unavailable")
        return "app"

    def attr_raw(self, handle: object, name: str) -> str | None:
        return "window" if name == "AXFocusedWindow" else None

    def attr(self, handle: object, name: str) -> str | None:
        return self.url if name == "AXDocument" else None

    def attrs(self, handle: object, names: list[str]) -> dict:
        return self.attributes if self.attributes is not None else {}


class Reader:
    def __init__(self, app: dict = SAFARI, ax: Ax | None = None, *, fails_front: bool = False) -> None:
        self.app, self.ax, self.fails_front = app, ax if ax is not None else Ax(), fails_front

    def front(self) -> dict:
        if self.fails_front:
            raise RuntimeError("front unavailable")
        return dict(self.app)


def request(reader: Reader | None = None, *, url: str | None = None, snapshot: Snapshot | None = None,
            final: bool = True, private: bool = False,
            front_url=None) -> browsercommands.BrowserCommandRequest:
    ask = front_url if front_url is not None else (lambda: url)
    return browsercommands.BrowserCommandRequest(reader or Reader(ax=Ax(url)), ask, snapshot, final, private)


def raising_url() -> str | None:
    raise RuntimeError("url unavailable")


@pytest.mark.parametrize(("expected", "reader", "kwargs"), [
    ((True, ""), None, {"url": None}),
    ((False, ""), None, {"url": None, "final": False}),
    ((False, ""), None, {"url": PUBLIC_URL}),
    ((False, BLOCKED), None, {"url": PRIVATE_URL}),
    ((False, BLOCKED), None, {"url": None, "private": True}),
    ((False, BLOCKED), Reader(NOTES), {"url": None}),
    ((False, MISSING_URL), None, {"url": None, "front_url": raising_url}),
    ((False, MISSING_URL), None, {"url": None, "front_url": lambda: "not a url"}),
])
def test_browser_command_verdicts(expected: tuple[bool, str], reader: Reader | None,
                                  kwargs: dict, opt_in: str) -> None:
    if "front_url" not in kwargs:
        kwargs = {**kwargs, "front_url": lambda: kwargs.get("url")}
    verdict = browsercommands.evaluate(request(reader, **kwargs))

    assert (verdict.allowed, verdict.reason) == expected


def test_the_default_preference_never_allows_browser_commands() -> None:
    verdict = browsercommands.evaluate(request(front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, MISSING_URL)
    assert browsercommands.is_enabled() is False


def test_a_failing_address_probe_reports_a_missing_url(opt_in: str) -> None:
    reader = Reader(ax=Ax(fails=True))
    verdict = browsercommands.evaluate(request(reader, front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, MISSING_URL)


def test_a_failing_front_probe_reports_a_missing_url(opt_in: str) -> None:
    reader = Reader(fails_front=True)
    verdict = browsercommands.evaluate(request(reader, front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, MISSING_URL)


def test_a_web_area_private_host_blocks_even_when_the_front_probe_is_empty(opt_in: str) -> None:
    attributes = {"AXRole": "AXWebArea", "AXURL": PRIVATE_URL, "AXChildren": []}
    reader = Reader(ax=Ax(attributes=attributes))
    verdict = browsercommands.evaluate(request(reader, front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, BLOCKED)


def test_an_explicitly_private_browser_app_blocks(opt_in: str) -> None:
    with open(opt_in, "w", encoding="utf-8") as file:
        json.dump({"browser_commands": True, "private_apps": ["com.apple.Safari"]}, file)
    preferences.load(opt_in)
    verdict = browsercommands.evaluate(request(front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, BLOCKED)


@pytest.mark.parametrize("snapshot", [
    Snapshot(app=dict(SAFARI), window="Incognito"),
    Snapshot(app=dict(SAFARI), elements=[Element(1, "AXTextField", "securefield", "Password", secure=True)]),
    Snapshot(app=dict(SAFARI), binding=Binding("Page", (), None, PRIVATE_URL)),
])
def test_a_sensitive_incognito_or_private_snapshot_blocks(snapshot: Snapshot, opt_in: str) -> None:
    verdict = browsercommands.evaluate(request(snapshot=snapshot, front_url=lambda: None))

    assert (verdict.allowed, verdict.reason) == (False, BLOCKED)


def test_errors_are_localized_and_keep_the_english_private_prefix() -> None:
    assert browsercommands.error_message("en", BLOCKED).startswith("this page or app is private")
    assert "privada" in browsercommands.error_message("es", BLOCKED)
    assert "read" in browsercommands.error_message("en", MISSING_URL)
    assert "URL" in browsercommands.error_message("es", MISSING_URL)


class Cloud(FakeSession):
    def __init__(self) -> None:
        super().__init__()
        self.received = []

    def handle(self, transcript: str, lang: str, t0: float | None = None, **kwargs: object) -> Report:
        self.received.append(kwargs)
        report = Report(lang=lang, transcript=transcript)
        report.answer = "done"
        report.actions = [action('open_url "https://example.org/"')]
        report.finished = True
        return report


def make_command(reader: Reader) -> tuple[LiveCommand, Cloud]:
    cloud = Cloud()
    session = FakeSession()
    session.reader = reader
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({TEXT: [(0, "other", BRAIN, None, TEXT)]}),
                     log=lambda *_: None, cloud=cloud, decide=lambda note: None)
    return lc, cloud


def test_the_final_request_falls_back_to_one_blind_browser_command(opt_in: str) -> None:
    lc, cloud = make_command(Reader())
    try:
        rep = lc.finish(TEXT, "en")

        assert len(cloud.received) == 1
        assert cloud.received[0]["browser_command"] is True
        assert set(cloud.received[0]) == {"browser_command", "forbid", "permit", "max_rounds"}
        assert rep.answer == "done"
        assert [item["line"] for item in rep.actions] == ['open_url "https://example.org/"']
    finally:
        lc.close()


def test_a_partial_request_never_uses_the_browser_command_fallback(opt_in: str) -> None:
    lc, cloud = make_command(Reader())
    try:
        lc.update(TEXT, "en")
        lc.update(TEXT, "en")

        assert cloud.received == []
    finally:
        lc.close()


def test_a_blocked_browser_command_reports_a_localized_error(opt_in: str) -> None:
    reader = Reader(ax=Ax(PRIVATE_URL))
    lc, cloud = make_command(reader)
    events = []
    lc.on_event = lambda kind, data: events.append((kind, data))
    try:
        lc.finish(TEXT, "es")

        assert cloud.received == []
        assert ("error", {"message": browsercommands.error_message("es", BLOCKED)}) in events
    finally:
        lc.close()


def test_a_failing_address_probe_reports_the_localized_missing_url_error(opt_in: str) -> None:
    reader = Reader(ax=Ax(fails=True))
    lc, cloud = make_command(reader)
    events = []
    lc.on_event = lambda kind, data: events.append((kind, data))
    try:
        lc.finish(TEXT, "es")

        assert cloud.received == []
        assert ("error", {"message": browsercommands.error_message("es", MISSING_URL)}) in events
    finally:
        lc.close()
