"""The planner connection warm-up: no body, no key, and never a failure.

Fakes only: an httpx MockTransport stands in for the network (AGENTS.md rules 1 and 2).
"""
from __future__ import annotations

import httpx
import pytest

from runtime.planner import ChatBrain


@pytest.fixture
def make_brain():
    brains = []

    def factory(handler, **kwargs) -> ChatBrain:
        brain = ChatBrain(provider="local", base_url="http://127.0.0.1", **kwargs)
        brain.http.close()
        brain.http = httpx.Client(transport=httpx.MockTransport(handler))
        brains.append(brain)
        return brain

    yield factory

    for brain in brains:
        brain.http.close()


def test_warm_opens_the_connection_with_no_body_and_no_key(make_brain):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    brain = make_brain(handler)

    brain.warm()

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].content == b""
    assert "authorization" not in seen[0].headers


def test_warm_does_not_send_a_key_even_when_one_is_configured(make_brain):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    brain = make_brain(handler, api_key="a-real-looking-key")

    brain.warm()

    assert len(seen) == 1
    assert "authorization" not in seen[0].headers


def test_a_failing_transport_does_not_raise(make_brain):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to the endpoint")

    brain = make_brain(handler)

    brain.warm()
