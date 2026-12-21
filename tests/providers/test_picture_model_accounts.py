from __future__ import annotations

import json
from dataclasses import dataclass

import httpx
import pytest

from runtime.planner import ChatBrain

PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
LOOK_MODEL = "anthropic/claude-sonnet-5"


@dataclass(frozen=True)
class Account:
    provider: str
    base_model: str
    routed_model: str
    base_url: str | None = None


ACCOUNTS = (
    Account("openrouter", "openai/gpt-6.1-terra", "openai/gpt-6.2-sol"),
    Account("vercel", "google/gemini-3.1-flash-lite", "google/gemini-3.5-flash"),
    Account("gemini", "gemini-3.1-flash-lite", "gemini-helium"),
    Account("compatible", "custom/plain-model", "custom/routed-model", "https://custom.example/v1"),
)


@pytest.fixture(autouse=True)
def clear_look_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_LOOK_MODEL", raising=False)


def make_brain(account: Account) -> tuple[ChatBrain, list[dict[str, object]]]:
    bodies: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))

        return httpx.Response(200, text=STREAM)

    brain = ChatBrain(account.provider, model=account.base_model, base_url=account.base_url, api_key="fake")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    brain.log_usage = False

    return brain, bodies


def plan_once(account: Account, routed: bool, picture: str | None) -> tuple[ChatBrain, list[dict[str, object]]]:
    brain, bodies = make_brain(account)
    brain.selected_model = account.routed_model if routed else None
    try:
        list(brain.plan("en", "press Red", None, [], picture=picture))
    finally:
        brain.http.close()

    return brain, bodies


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda account: account.provider)
@pytest.mark.parametrize("routed", [False, True], ids=["unset", "set"])
@pytest.mark.parametrize("picture", [None, PICTURE], ids=["no_picture", "picture"])
def test_the_routed_model_survives_a_picture_turn(account: Account, routed: bool,
                                                  picture: str | None) -> None:
    brain, bodies = plan_once(account, routed, picture)

    expected = account.routed_model if routed else account.base_model
    assert len(bodies) == 1
    assert bodies[0]["model"] == expected
    assert brain.last.model == expected


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda account: account.provider)
def test_a_routed_picture_turn_still_carries_the_picture(account: Account) -> None:
    _, bodies = plan_once(account, True, PICTURE)

    assert bodies[0]["model"] == account.routed_model
    assert isinstance(bodies[0]["messages"][-1]["content"], list)


def test_a_configured_picture_model_applies_only_on_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK_MODEL", LOOK_MODEL)

    for account in ACCOUNTS:
        _, bodies = plan_once(account, False, PICTURE)
        expected = LOOK_MODEL if account.provider == "openrouter" else account.base_model

        assert bodies[0]["model"] == expected, account.provider
