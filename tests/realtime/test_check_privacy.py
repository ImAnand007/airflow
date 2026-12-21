from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from runtime import preferences
from runtime.guide import gate
from runtime.intelligence.policy import Policy
from runtime.planner import ChatBrain
from runtime.realtime.build import _runner
from runtime.realtime.fake import FakeAudioOut, FakeBackend
from runtime.realtime.runner import ConversationRunner
from tests.realtime.test_agent import tool_call
from tests.realtime.test_build_guide import FakeParts
from tests.support.axfakes import CountingAX, FakeReader
from tests.support.live_fakes import FakeExecutor


@pytest.fixture(autouse=True)
def clear_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def conversation(url: str, tmp_path: Path, during_refresh: Callable[[CountingAX], None] | None = None
                 ) -> tuple[ConversationRunner, FakeBackend, list[httpx.Request], CountingAX]:
    preferences.save(preferences.Preferences(judge=True, look_always=False), str(tmp_path / "settings.json"))
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"screen": 0.1})}}]})

    brain = ChatBrain("openrouter", api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    planner = SimpleNamespace(primary=brain, controls=SimpleNamespace(policy=Policy(primary="key")))
    nodes = {
        "app": {"AXFocusedWindow": "window", "AXMenuBar": None},
        "window": {"AXRole": "AXWindow", "AXTitle": "Page", "AXFrame": [0, 0, 600, 400],
                   "AXChildren": ["web"]},
        "web": {"AXRole": "AXWebArea", "AXURL": url, "AXFrame": [0, 0, 600, 400], "AXChildren": []},
    }
    accessibility = CountingAX(nodes)
    accessibility.last_error = None
    reader = FakeReader(accessibility)
    parts = FakeParts(gate.wrap(FakeExecutor()))
    parts.reader = reader
    parts.live.session = SimpleNamespace(brain=object(), watches=None)
    parts.live.cloud = SimpleNamespace(brain=planner)
    if during_refresh is not None:
        parts.live.refresh_planner = lambda: during_refresh(accessibility)
    backend = FakeBackend([tool_call("check", {"question": "Is it empty?"})])
    host = SimpleNamespace(audio=SimpleNamespace(mic=lambda: object()),
                           voice=SimpleNamespace(audio_out=FakeAudioOut))
    runner = _runner(backend, host, parts)
    assert runner is not None

    return runner, backend, requests, accessibility


def test_private_page_is_checked_locally(tmp_path: Path) -> None:
    runner, backend, requests, _ = conversation("https://mail.google.com/", tmp_path)

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes")]
    assert requests == []


def test_public_page_uses_the_cloud_judge(tmp_path: Path) -> None:
    runner, backend, requests, _ = conversation("https://example.org/", tmp_path)

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "no")]
    assert len(requests) == 1


def test_disabling_judge_during_conversation_prevents_model_calls(tmp_path: Path) -> None:
    runner, backend, requests, _ = conversation("https://example.org/", tmp_path)
    preferences.save(preferences.Preferences(judge=False, look_always=False), str(tmp_path / "settings.json"))

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes")]
    assert requests == []


def test_cached_private_screen_is_not_sent_after_the_page_changes(tmp_path: Path) -> None:
    runner, backend, requests, accessibility = conversation("https://mail.google.com/", tmp_path)
    backend.queue([tool_call("check", {"question": "Is it empty?"}, "c2")])
    runner._agent.step(0.0)
    accessibility.nodes["web"]["AXURL"] = "https://example.org/"

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes"), ("c2", "yes")]
    assert requests == []


def test_cached_public_screen_is_not_sent_after_opening_a_private_page(tmp_path: Path) -> None:
    runner, backend, requests, accessibility = conversation("https://example.org/", tmp_path)
    backend.queue([tool_call("check", {"question": "Is it empty?"}, "c2")])
    runner._agent.step(0.0)
    accessibility.nodes["web"]["AXURL"] = "https://mail.google.com/"

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "no"), ("c2", "yes")]
    assert len(requests) == 1


def test_unreadable_browser_address_is_checked_locally(tmp_path: Path) -> None:
    runner, backend, requests, _ = conversation("", tmp_path)

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes")]
    assert requests == []


def test_user_private_site_is_checked_locally(tmp_path: Path) -> None:
    runner, backend, requests, _ = conversation("https://example.org/", tmp_path)
    preferences.save(preferences.Preferences(judge=True, look_always=False, private_sites=("example.org",)),
                     str(tmp_path / "settings.json"))

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes")]
    assert requests == []


def test_private_page_opened_while_refreshing_consent_is_not_sent(tmp_path: Path) -> None:
    def open_private_page(accessibility: CountingAX) -> None:
        accessibility.nodes["web"]["AXURL"] = "https://mail.google.com/"

    runner, backend, requests, _ = conversation("https://example.org/", tmp_path, open_private_page)

    runner._agent.step(0.0)

    assert backend.answers == [("c1", "yes")]
    assert requests == []
