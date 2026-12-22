from __future__ import annotations

import json
from dataclasses import asdict, replace
from pathlib import Path

import httpx
import pytest

from runtime import clicktrail
from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL, can_escalate
from runtime.intelligence.budget import Allowance
from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.outcomes import Outcome, record
from runtime.intelligence.policy import Policy, read_policy
from runtime.intelligence.request import Request
from runtime.intelligence.routing import Routing
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain
from runtime.progress.cycles import CYCLE, UNDONE_CLICKS
from runtime.progress.messages import ANSWER_SIGHT_HINT, NO_EFFECT, TEXT_CHANGED

TERRA = "openai/gpt-6.1-terra"
SONNET = "anthropic/claude-sonnet-5"
POLICY = Policy(primary="key", complex_model=TERRA, visual_model=SONNET, recovery_model=SONNET)
LOOKED = "look   -> a picture is attached to this turn"
REQUEST = Request("es", "poné el deslizador en 20", None, [], None)


def test_old_preferences_keep_monthly_limits_and_prior_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"primary":"key","fallback":"none","profile":"balanced","model":"","limit_cents":75,'
                    '"alert_percent":80}')

    assert read_policy(path) == Policy(primary="key", limit_cents=75)


@pytest.mark.parametrize("change", [
    {"visual_model": "deepseek/deepseek-v4-pro"}, {"complex_model": "unlisted"},
    {"recovery_model": None}, {"adaptive": 1}, {"allow_recovery": "yes"}, {"reasoning": 0},
    {"primary": "vercel"}, {"unrecognized": 1},
])
def test_unsupported_routes_are_rejected_at_load(tmp_path: Path, change: dict[str, object]) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(asdict(POLICY) | change))

    with pytest.raises(ValueError):
        read_policy(path)


@pytest.mark.parametrize(("language", "command"), [
    ("es", "arrastrá el archivo"), ("es", "arrastrar el archivo"), ("en", "drag the selected row"),
    ("es", "cambiá el tamaño de fuente"), ("en", "open notes and paste the list"),
])
def test_complex_requests_use_the_configured_model(tmp_path: Path, language: str, command: str) -> None:
    route = Routing(POLICY, tmp_path / "usage", DEFAULT_MODEL).choose(
        replace(REQUEST, language=language, transcript=command), None
    )

    assert route.category == "complex" and route.model == TERRA and not route.reasoning


def test_an_unrelated_slider_on_screen_does_not_change_the_route(tmp_path: Path) -> None:
    snapshot = Snapshot(app={}, elements=[Element(1, "AXSlider", "slider", "Red")])
    routing = Routing(POLICY, tmp_path / "usage", DEFAULT_MODEL)
    request = Request("en", "press Blue", snapshot, [], None)

    assert routing.choose(request, None).model == DEFAULT_MODEL
    assert routing.choose(replace(request, transcript="press Red"), None).model == TERRA


def test_learning_is_limited_to_the_configured_route_and_primary(tmp_path: Path) -> None:
    path = tmp_path / "usage"
    assert Store(path).set_enabled(True)
    for _ in range(5):
        record(path, Outcome("complex", DEFAULT_MODEL, True, 100, 0.1))
        record(path, Outcome("complex", TERRA, False, 100, 0.1))
        record(path, Outcome("complex", SONNET, True, 10, 0.01))

    routing = Routing(replace(POLICY, adaptive=True), path, DEFAULT_MODEL)

    assert routing.choose(REQUEST, None).model == DEFAULT_MODEL
    assert Store(path).set_enabled(False)
    assert routing.choose(REQUEST, None).model == TERRA


def is_judge_request(request: httpx.Request) -> bool:
    """Whether a request is the judge's typed question, which is never streamed."""
    return json.loads(request.content).get("stream") is False


class Gateway:
    def __init__(self, path: Path, policy: Policy) -> None:
        self.requests: list[httpx.Request] = []
        self.measurement = Measurement(Store(path))
        controls = Controls(policy, Allowance(path), self.measurement, lambda: True)
        brain = ChatBrain("openrouter", model=policy.selection("key") or DEFAULT_MODEL, api_key="fake")
        brain.http.close()
        brain.http = httpx.Client(transport=httpx.MockTransport(self.route))
        self.dispatch = VisualDispatch(brain, controls)

    def route(self, request: httpx.Request) -> httpx.Response:
        """Answer a planner turn from the script; this gateway has no judge, so its question is refused."""
        if is_judge_request(request):
            return httpx.Response(503)

        return self.respond(request)

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Keep the wire payload in memory without contacting a provider."""
        self.requests.append(request)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n')

    def close(self) -> None:
        """Flush the test database and release the fake transport."""
        self.measurement.close()
        self.dispatch.primary.http.close()


def test_recovery_starts_a_new_exchange_and_does_not_leak_to_the_next_task(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    planner = gateway.dispatch
    conversation = Conversation("system")
    list(planner.plan("es", REQUEST.transcript, None, [], conversation=conversation))
    planner.escalate(ESCALATION_MODEL)
    list(planner.plan("es", "second", None, [], conversation=conversation))
    planner.restore()
    list(planner.plan("en", "press Blue", None, []))
    gateway.close()

    bodies = [json.loads(request.content) for request in gateway.requests]
    assert [body["model"] for body in bodies] == [TERRA, SONNET, DEFAULT_MODEL]
    assert bodies[0]["reasoning"] == bodies[2]["reasoning"] == {"enabled": False}
    assert bodies[1]["reasoning"] == {"effort": "low"}
    assert REQUEST.transcript not in str(bodies[1]["messages"])


@pytest.mark.parametrize(("history", "notes", "thinks"), [
    ([], [clicktrail.HINT], True),
    (["press #1 5 5"], [UNDONE_CLICKS.format(count=3)], True),
    (["press #1", NO_EFFECT], None, True),
    (['answer "I cannot see it"', ANSWER_SIGHT_HINT], None, True),
    (["press #1", CYCLE.format(width=1, count=2), NO_EFFECT], None, True),
    (["press #1", CYCLE.format(width=2, count=2), "look   -> a picture is attached to this turn"], None, True),
    (['type #7 "mate"', 'key enter   -> brought up: button "Saving"', LOOKED], None, True),
    (['type #7 "mate"', LOOKED, LOOKED], None, True),
    (['type #7 "mate"', "key enter"], None, False),
    (['type #7 "mate"', "press #1 5 5", LOOKED], None, False),
    ([LOOKED], None, False),
    (["press #1", NO_EFFECT, "press #2", TEXT_CHANGED], None, False),
    (["press #1"], ["a note"], False),
])
def test_a_turn_thinks_only_when_there_is_something_to_work_out(tmp_path: Path, history: list[str],
                                                                notes: list[str] | None, thinks: bool) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    list(gateway.dispatch.plan("en", "press Blue", None, history, notes))
    gateway.close()

    assert json.loads(gateway.requests[0].content)["reasoning"] == ({"effort": "low"} if thinks else {"enabled": False})


@pytest.mark.parametrize("is_open", [True, False])
def test_a_turn_thinks_when_an_open_menu_asks_for_a_choice(tmp_path: Path, is_open: bool) -> None:
    screen = Snapshot(app={}, context_menu=is_open, elements=[Element(1, "AXMenuItem", "menuitem", "4:30 p. m.")])
    gateway = Gateway(tmp_path / "usage", POLICY)
    list(gateway.dispatch.plan("en", "the meeting is at 16:30", screen, []))
    gateway.close()

    assert json.loads(gateway.requests[0].content)["reasoning"] == ({"effort": "low"} if is_open else {"enabled": False})


def test_a_picture_turn_follows_escalation_to_a_model_that_reads_pictures(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", replace(POLICY, recovery_model=TERRA))
    gateway.dispatch.escalate(ESCALATION_MODEL)
    list(gateway.dispatch.plan("en", "fix the layout", None, [], picture="fake"))
    gateway.close()

    assert json.loads(gateway.requests[0].content)["model"] == TERRA


def test_a_picture_turn_keeps_its_model_when_the_recovery_model_is_text_only(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", replace(POLICY, recovery_model="deepseek/deepseek-v4-pro"))
    gateway.dispatch.escalate(ESCALATION_MODEL)
    list(gateway.dispatch.plan("en", "draw", None, [], picture="fake"))
    gateway.close()

    assert json.loads(gateway.requests[0].content)["model"] == SONNET


@pytest.mark.parametrize("policy", [replace(POLICY, model=SONNET), replace(POLICY, profile="fast"),
                                   replace(POLICY, allow_recovery=False)])
def test_a_manual_choice_or_disabled_recovery_prevents_escalation(tmp_path: Path, policy: Policy) -> None:
    gateway = Gateway(tmp_path / "usage", policy)

    assert not can_escalate(gateway.dispatch)
    gateway.close()


def test_a_text_only_pin_never_receives_or_redirects_an_image(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", Policy(primary="key", model="deepseek/deepseek-v4-pro"))

    list(gateway.dispatch.plan("en", "draw", None, [], picture="fake"))
    gateway.close()

    body = json.loads(gateway.requests[-1].content)
    assert body["model"] == "deepseek/deepseek-v4-pro"
    assert isinstance(body["messages"][-1]["content"], str)
    assert "fake" not in str(body["messages"])


def test_automatic_flash_without_the_speed_suffix_can_still_recover(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    gateway.dispatch.primary.model = DEFAULT_MODEL.removesuffix(":nitro")

    assert can_escalate(gateway.dispatch)
    gateway.close()


def test_escalation_is_allowed_when_thinking_is_the_only_upgrade(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    gateway.dispatch.tier = THINKING

    assert can_escalate(gateway.dispatch)
    gateway.close()


def test_escalation_is_allowed_when_reasoning_is_already_on_and_the_recovery_is_stronger(
        tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", replace(POLICY, reasoning=True))
    gateway.dispatch.tier = THINKING

    assert can_escalate(gateway.dispatch)
    gateway.close()


def test_escalation_is_allowed_for_a_command_on_the_default_model(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", POLICY)
    gateway.dispatch.tier = FAST

    assert can_escalate(gateway.dispatch)
    gateway.close()


def test_named_selection_goals_use_complex_routing_before_the_control_appears(tmp_path: Path) -> None:
    routing = Routing(POLICY, tmp_path / "unused", DEFAULT_MODEL)

    route = routing.choose(replace(REQUEST, transcript="en Fruta elegí Manzana"), None)

    assert route.model == TERRA


def test_control_labels_and_transcripts_share_token_boundaries(tmp_path: Path) -> None:
    snapshot = Snapshot(app={}, elements=[Element(1, "AXSlider", "slider", "Wi‑Fi   power:")])
    request = Request("en", "adjust Wi Fi power", snapshot, [], None)

    assert Routing(POLICY, tmp_path / "usage", DEFAULT_MODEL).choose(request, None).model == TERRA


def test_an_incorrect_language_hint_preserves_control_markers(tmp_path: Path) -> None:
    request = Request("en", "arrastrá el archivo", None, [], None)

    assert Routing(POLICY, tmp_path / "usage", DEFAULT_MODEL).choose(request, None).model == TERRA
