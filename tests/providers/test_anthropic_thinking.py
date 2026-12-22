from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.conversation import Conversation
from runtime.intelligence.budget import Allowance
from runtime.intelligence.catalog import FAST
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.progress.messages import NO_EFFECT
from runtime.providers import reading
from runtime.providers.anthropic import AnthropicBrain
from runtime.providers.thinking import Depth, thinking_fields
from tests.providers.test_anthropic_wire import PICTURE, STREAM
from tests.providers.test_registry import GOOD_QUIRK, providers_table

SETBACK = ["press #4", NO_EFFECT]
QUIET = {"effort": "low"}
DEEPER = {"effort": "medium"}
DEPTH = Depth(effort="low", thinking_effort="medium", budget_in_tokens=1024)

Build = Callable[..., VisualDispatch]


@pytest.fixture
def bodies() -> list[dict[str, object]]:
    return []


@pytest.fixture
def dispatch_for(tmp_path: Path, bodies: list[dict[str, object]]) -> Iterator[Build]:
    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))

        return httpx.Response(200, text=STREAM)

    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    client = httpx.Client(transport=httpx.MockTransport(respond))

    def build(model: str | None = None) -> VisualDispatch:
        brain = AnthropicBrain(model, api_key="fake", http=client)

        return VisualDispatch(brain, Controls(Policy(primary="anthropic"), Allowance(path), measurement, lambda: True))

    yield build

    measurement.close()
    client.close()


@pytest.mark.parametrize(("model", "quiet", "thinking"), [
    ("claude-opus-5-5", None, None),
    ("claude-opus-5-6", None, None),
    ("claude-sonnet-5-6", None, None),
    ("claude-fable-5-2", None, None),
    ("claude-sonnet-5-5", {"type": "between_tools"}, None),
    ("claude-haiku-5-5", {"type": "disabled"}, None),
    ("claude-opus-4-8", None, {"type": "adaptive"}),
    ("claude-sonnet-4-6", None, {"type": "adaptive"}),
])
def test_a_turn_after_a_setback_thinks_and_the_rest_stay_quick(
    dispatch_for: Build, bodies: list[dict[str, object]], model: str,
    quiet: dict[str, str] | None, thinking: dict[str, str] | None,
) -> None:
    dispatch = dispatch_for(model)
    for history in ([], SETBACK, [*SETBACK, "press #5"]):
        list(dispatch.plan("en", "press the button", None, history))

    assert [body["output_config"] for body in bodies] == [QUIET, DEEPER, QUIET]
    assert [body.get("thinking") for body in bodies] == [quiet, thinking, quiet]
    assert {body["model"] for body in bodies} == {model}


def test_a_family_that_takes_no_effort_thinks_within_a_small_budget(
    dispatch_for: Build, bodies: list[dict[str, object]],
) -> None:
    dispatch = dispatch_for("claude-haiku-4-5-20251001")
    for history in ([], SETBACK):
        list(dispatch.plan("en", "press the button", None, history))

    assert all("output_config" not in body for body in bodies)
    assert [body.get("thinking") for body in bodies] == [None, {"type": "enabled", "budget_tokens": 1024}]
    assert bodies[1]["max_tokens"] > 1024


def test_an_open_ended_activity_thinks_from_its_first_turn(
    dispatch_for: Build, bodies: list[dict[str, object]],
) -> None:
    dispatch = dispatch_for()

    list(dispatch.plan("en", "play chess", None, []))

    assert bodies[0]["output_config"] == DEEPER
    assert bodies[0]["model"] == dispatch.primary.model


def test_the_turn_is_reported_with_its_route_and_its_own_model(dispatch_for: Build) -> None:
    dispatch = dispatch_for()

    list(dispatch.plan("en", "press the button", None, []))
    assert (dispatch.last.route, dispatch.last.model) == (FAST, dispatch.primary.model)

    list(dispatch.plan("en", "press the button", None, [], picture=PICTURE))
    assert dispatch.last.model == dispatch.primary.model and dispatch.last.has_picture


def test_thinking_keeps_the_exchange_and_its_cached_instructions(
    dispatch_for: Build, bodies: list[dict[str, object]],
) -> None:
    dispatch = dispatch_for()
    conversation = Conversation("instructions", 16)
    for history in ([], SETBACK):
        list(dispatch.plan("en", "press the button", None, history, conversation=conversation))

    assert bodies[0]["system"] == bodies[1]["system"]
    assert [message["role"] for message in bodies[1]["messages"]] == ["user", "assistant", "user"]


def test_a_turn_that_thinks_never_works_less_than_the_configured_effort() -> None:
    fields = thinking_fields("claude-opus-5-5", Depth("high", "medium", 1024), is_called_for=True)

    assert fields == {"output_config": {"effort": "high"}}


@pytest.mark.parametrize("effort", ["xhigh", "max"])
@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-haiku-5-5"])
def test_thinking_is_not_turned_off_at_an_effort_that_refuses_it(model: str, effort: str) -> None:
    fields = thinking_fields(model, Depth(effort, "medium", 1024), is_called_for=False)

    assert fields == {"output_config": {"effort": effort}}


def test_a_model_no_rule_names_is_told_its_effort_alone() -> None:
    assert thinking_fields("a-model-of-tomorrow", DEPTH, is_called_for=False) == {"output_config": QUIET}
    assert thinking_fields("a-model-of-tomorrow", DEPTH, is_called_for=True) == {"output_config": DEEPER}


def test_a_way_of_thinking_this_project_does_not_know_is_refused() -> None:
    with pytest.raises(ValueError):
        reading.parse(providers_table(quirks={"example": GOOD_QUIRK | {"thinking": "sometimes"}}))
