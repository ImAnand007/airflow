from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError
from runtime.intelligence.dispatch import VisualDispatch
from runtime.lang import document
from runtime.planner import ChatBrain
from runtime.providers.anthropic import AnthropicBrain
from tests.planning.test_plannerfailure import Failing
from tests.providers.test_ratelimits import CHAT_ANSWER, dispatch_over
from tests.support.longtask_fakes import BoardSession

PICTURE = "data:image/jpeg;base64,AAAA"
KEY_REFUSAL = {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}
EXPIRED_KEY = {"code": 400, "message": "API key expired. Please renew the API key.", "status": "INVALID_ARGUMENT",
               "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]}
LOW_BALANCE = {"type": "invalid_request_error",
               "message": "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing."}
OTHER_REFUSALS = [
    {"error": {"code": 400, "message": "Request contains an invalid argument.", "status": "INVALID_ARGUMENT"}},
    [{"error": {"code": 400, "message": "Request contains an invalid argument.", "details": ["odd", None]}}],
    {"error": {"message": "messages: the text 'API key not valid' and 'your credit balance is too low' is too long"}},
    {"error": {"message": ["API key not valid"]}}, {"error": "API key not valid"}, [], [1, 2], "API key not valid", None,
]

Respond = Callable[[httpx.Request], httpx.Response]
Build = Callable[[object], tuple[VisualDispatch, list[httpx.Request]]]


@pytest.fixture
def refusing(tmp_path: Path) -> Iterator[Callable[..., tuple[VisualDispatch, list[httpx.Request]]]]:
    clients: list[httpx.Client] = []

    def build(body: object, status: int = 400, provider: str = "gemini",
              backup: Callable[[], ChatBrain] | None = None) -> tuple[VisualDispatch, list[httpx.Request]]:
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(status, json=body)

        clients.append(httpx.Client(transport=httpx.MockTransport(respond)))
        if provider == "anthropic":
            return dispatch_over(AnthropicBrain(api_key="fake", http=clients[-1]), tmp_path, backup), requests

        brain = ChatBrain(provider, api_key="fake")
        brain.http.close()
        brain.http = clients[-1]

        return dispatch_over(brain, tmp_path, backup), requests

    yield build

    for client in clients:
        client.close()


def failure_of(dispatch: VisualDispatch, picture: str | None = None) -> BrainError:
    with pytest.raises(BrainError) as raised:
        list(dispatch.plan("en", "run", None, [], picture=picture))

    return raised.value


@pytest.mark.parametrize("body", [[{"error": KEY_REFUSAL}], {"error": KEY_REFUSAL}, [{"error": EXPIRED_KEY}]])
@pytest.mark.parametrize("picture", [None, PICTURE])
def test_a_key_that_gemini_refuses_with_a_400_is_a_refused_account(
    refusing: Build, body: object, picture: str | None,
) -> None:
    dispatch, requests = refusing(body)

    failure = failure_of(dispatch, picture)

    assert failure.status_code == 401
    assert failure.is_uncharged
    assert len(requests) == 1


def test_a_balance_that_anthropic_refuses_with_a_400_is_no_credit(refusing: Build) -> None:
    dispatch, requests = refusing({"type": "error", "error": LOW_BALANCE}, provider="anthropic")

    failure = failure_of(dispatch)

    assert failure.status_code == 402
    assert str(failure) == "anthropic HTTP 400"
    assert len(requests) == 1


def test_a_balance_that_ran_out_goes_to_the_backup(refusing: Build) -> None:
    backup = ChatBrain("openrouter", api_key="fake")
    backup.http.close()
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=CHAT_ANSWER))) as http:
        backup.http = http
        dispatch, _ = refusing({"error": LOW_BALANCE}, provider="anthropic", backup=lambda: backup)

        assert [action.verb for action in dispatch.plan("en", "run", None, [])] == ["done"]


@pytest.mark.parametrize("provider", ["gemini", "anthropic"])
@pytest.mark.parametrize("body", OTHER_REFUSALS)
def test_any_other_invalid_request_stays_one(refusing: Build, provider: str, body: object) -> None:
    dispatch, _ = refusing(body, provider=provider)

    assert failure_of(dispatch).status_code == 400


@pytest.mark.parametrize("status", [404, 422, 500])
def test_the_same_words_with_another_status_change_nothing(refusing: Build, status: int) -> None:
    dispatch, _ = refusing({"error": KEY_REFUSAL}, status=status)
    dispatch.resend_pauses = ()

    assert failure_of(dispatch).status_code == status


def test_a_refusal_whose_body_never_arrives_keeps_its_status(tmp_path: Path) -> None:
    def broken() -> Iterator[bytes]:
        yield b'{"error":'
        raise httpx.ReadError("lost")

    respond: Respond = lambda request: httpx.Response(400, content=broken())
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        failure = failure_of(dispatch_over(AnthropicBrain(api_key="fake", http=http), tmp_path))

    assert failure.status_code == 400
    assert failure.is_uncharged


@pytest.mark.parametrize("lang", ["es", "en"])
def test_a_refused_key_is_told_in_the_persons_language(refusing: Build, lang: str) -> None:
    dispatch, _ = refusing([{"error": KEY_REFUSAL}])

    report = BoardSession(Failing(failure_of(dispatch))).handle("play a game", lang)

    assert report.error == document(lang)["answers"]["account_refused"]
