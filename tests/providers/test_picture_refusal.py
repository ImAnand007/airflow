from __future__ import annotations

import httpx
import pytest

from runtime import model_options
from runtime.errors import BrainError

from tests.providers.test_reasoning_retry import FakeEndpoint, a_brain

PICTURE = "data:image/jpeg;base64,AAAA"
STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
REASONING_REFUSAL = {"error": {"message": "Reasoning is mandatory for this endpoint and cannot be disabled."}}
NO_PICTURES = {"error": {"code": 500, "type": "server_error", "message": "image input is not supported - hint: "
                         "if this is unexpected, you may need to provide the mmproj"}}
UNRELATED_REFUSAL = {"error": {"message": "The request could not be served right now."}}


def a_refusal(body: object) -> httpx.Response:
    return httpx.Response(400, json=body)


def test_a_refusal_about_something_else_never_marks_the_model_text_only() -> None:
    model = "example/unrelated-refusal"
    endpoint = FakeEndpoint([a_refusal(UNRELATED_REFUSAL), a_refusal(UNRELATED_REFUSAL)])
    brain = a_brain(endpoint, model)
    brain.limited_reasoning = True
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "look", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 2
    assert str(raised.value).endswith("The request could not be served right now.")
    assert brain.last.picture_omitted is True
    assert model_options.supports_picture("openrouter", model) is True


def test_a_later_turn_still_carries_the_picture_after_an_unrelated_refusal() -> None:
    model = "example/transient-refusal"
    endpoint = FakeEndpoint([a_refusal(UNRELATED_REFUSAL), a_refusal(UNRELATED_REFUSAL),
                             httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model)
    brain.limited_reasoning = True
    try:
        with pytest.raises(BrainError):
            list(brain.plan("en", "look", None, [], picture=PICTURE))
        list(brain.plan("en", "look", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert isinstance(endpoint.bodies[2]["messages"][-1]["content"], list)
    assert brain.last.has_picture is True and brain.last.picture_omitted is False


def test_a_reasoning_refusal_keeps_the_picture_when_its_retry_is_accepted() -> None:
    model = "example/reasoning-mandatory"
    endpoint = FakeEndpoint([a_refusal(REASONING_REFUSAL), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model)
    try:
        list(brain.plan("en", "look", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert [body["reasoning"] for body in endpoint.bodies] == [{"enabled": False}, {"effort": "low"}]
    assert isinstance(endpoint.bodies[0]["messages"][-1]["content"], list)
    assert isinstance(endpoint.bodies[1]["messages"][-1]["content"], list)
    assert brain.last.has_picture is True and brain.last.picture_omitted is False
    assert brain.reasoning_memory.rejects("openrouter", model)


def test_a_refusal_message_is_matched_whatever_its_case() -> None:
    model = "example/loud-reasoning"
    message = {"error": {"message": "THIS ENDPOINT CANNOT DISABLE REASONING."}}
    endpoint = FakeEndpoint([a_refusal(message), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model)
    try:
        list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert [body["reasoning"] for body in endpoint.bodies] == [{"enabled": False}, {"effort": "low"}]
    assert brain.reasoning_memory.rejects("openrouter", model)


def test_a_refusal_that_does_not_name_reasoning_is_never_remembered() -> None:
    model = "example/quiet-refusal"
    endpoint = FakeEndpoint([a_refusal(UNRELATED_REFUSAL), httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model)
    try:
        list(brain.plan("en", "press Red", None, []))
    finally:
        brain.http.close()

    assert [body["reasoning"] for body in endpoint.bodies] == [{"enabled": False}, {"effort": "low"}]
    assert not brain.reasoning_memory.rejects("openrouter", model)


def test_a_model_learned_as_text_only_gets_the_element_list_and_no_picture() -> None:
    model = "example/learned-text-only"
    model_options.remember_text_only("openrouter", model)
    endpoint = FakeEndpoint([httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model)
    try:
        list(brain.plan("en", "press Red", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    content = endpoint.bodies[0]["messages"][-1]["content"]
    assert isinstance(content, str) and "press Red" in content and PICTURE not in content
    assert brain.last.has_picture is False and brain.last.picture_omitted is True


def test_a_local_server_that_reads_no_pictures_gets_the_turn_without_one_and_is_not_sent_another() -> None:
    model = "local-text-only"
    endpoint = FakeEndpoint([httpx.Response(500, json=NO_PICTURES), httpx.Response(200, text=STREAM),
                             httpx.Response(200, text=STREAM)])
    brain = a_brain(endpoint, model, provider="lmstudio")
    try:
        first = list(brain.plan("en", "press Red", None, [], picture=PICTURE))
        list(brain.plan("en", "press Blue", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert [action.line() for action in first] == ["done"]
    assert [isinstance(body["messages"][-1]["content"], list) for body in endpoint.bodies] == [True, False, False]


def test_a_cloud_account_that_fails_with_the_same_words_is_not_sent_another_request() -> None:
    endpoint = FakeEndpoint([httpx.Response(500, json=NO_PICTURES)])
    brain = a_brain(endpoint, "example/failing")
    try:
        with pytest.raises(BrainError, match="image input is not supported"):
            list(brain.plan("en", "press Red", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 1


def test_a_server_that_fails_for_another_reason_is_not_asked_again_without_the_picture() -> None:
    endpoint = FakeEndpoint([httpx.Response(500, json={"error": {"message": "out of memory"}})])
    brain = a_brain(endpoint, "local-broken", provider="lmstudio")
    try:
        with pytest.raises(BrainError, match="out of memory"):
            list(brain.plan("en", "press Red", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 1
    assert model_options.supports_picture("lmstudio", "local-broken")


def test_at_most_one_retry_of_each_kind_is_sent() -> None:
    model = "example/three-refusals"
    endpoint = FakeEndpoint([a_refusal(REASONING_REFUSAL), a_refusal(UNRELATED_REFUSAL),
                             a_refusal(UNRELATED_REFUSAL)])
    brain = a_brain(endpoint, model)
    try:
        with pytest.raises(BrainError) as raised:
            list(brain.plan("en", "look", None, [], picture=PICTURE))
    finally:
        brain.http.close()

    assert len(endpoint.bodies) == 3
    assert [body["reasoning"] for body in endpoint.bodies] == [
        {"enabled": False}, {"effort": "low"}, {"effort": "low"}]
    assert isinstance(endpoint.bodies[1]["messages"][-1]["content"], list)
    assert isinstance(endpoint.bodies[2]["messages"][-1]["content"], str)
    assert "Reasoning is mandatory" in str(raised.value)
    assert model_options.supports_picture("openrouter", model) is True
    assert not brain.reasoning_memory.rejects("openrouter", model)
