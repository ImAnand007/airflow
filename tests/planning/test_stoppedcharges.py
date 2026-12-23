from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import BrainError, Interrupted, OverBudget
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import LITE, Policy, recommended
from runtime.intelligence.pricing import charge, settled
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.model_options import MAX_TOKENS_WITH_REASONING
from runtime.planner import Call, ChatBrain
from runtime.unsettled import MOST_TOKENS_OF_A_PICTURE, Ceiling, ceiling_of

LIMITED = Policy(limit_cents=500)
PICTURE = "data:image/jpeg;base64," + "A" * 400_000
INPUT_PRICE, OUTPUT_PRICE = 0.30e-6, 2.50e-6     # of the model a Gemini command is sent to
LINE = {"choices": [{"delta": {"content": "wait\n"}}]}
PARTIAL_USAGE = {"prompt_tokens": 2200, "completion_tokens": 1}
FINAL_USAGE = {"prompt_tokens": 100, "completion_tokens": 20}


def event(content: dict[str, object]) -> bytes:
    return f"data: {json.dumps(content)}\n\n".encode()


def ending(reason: str = "stop", usage: dict[str, object] | None = FINAL_USAGE) -> list[bytes]:
    last: dict[str, object] = {"choices": [{"delta": {"content": ""}, "finish_reason": reason}]}

    return [event(last | ({"usage": usage} if usage else {})), b"data: [DONE]\n\n"]


class Month:
    def __init__(self, folder: Path) -> None:
        self.path = folder / "usage.sqlite3"
        self.is_wanted = True
        self.bodies: list[dict[str, object]] = []
        self.replies: list[Callable[[], Iterator[bytes]] | Exception | int] = []
        self.measurement = Measurement(Store(self.path))
        self.http = httpx.Client(transport=httpx.MockTransport(self.respond))

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply

        return httpx.Response(reply) if isinstance(reply, int) else httpx.Response(200, content=reply())

    def dispatch(self, provider: str = "gemini", model: str | None = None) -> VisualDispatch:
        brain = ChatBrain(provider, model=model, api_key="fake")
        brain.http.close()
        brain.http = self.http
        dispatch = VisualDispatch(brain, Controls(LIMITED, Allowance(self.path), self.measurement,
                                                  lambda: self.is_wanted))
        dispatch.resend_pauses = (0.0, 0.0)

        return dispatch

    def stopped_after(self, *events: dict[str, object]) -> Callable[[], Iterator[bytes]]:
        def reply() -> Iterator[bytes]:
            yield from map(event, events)
            self.is_wanted = False
            yield event(LINE)

        return reply

    def row(self) -> tuple[float, int, int]:
        with sqlite3.connect(self.path) as database:
            return database.execute("SELECT usd, pending, incomplete FROM allowance").fetchone()

    def close(self) -> None:
        self.measurement.close()
        self.http.close()


@pytest.fixture
def month(tmp_path: Path) -> Iterator[Month]:
    month = Month(tmp_path)
    yield month

    month.close()


def run(dispatch: VisualDispatch, picture: str | None = None) -> list[str]:
    return [action.verb for action in dispatch.plan("en", "request", None, [], picture=picture)]


def whole(*chunks: bytes) -> Callable[[], Iterator[bytes]]:
    return lambda: iter([event(LINE), *chunks])


@pytest.mark.parametrize("before", [[], [LINE], [LINE | {"usage": PARTIAL_USAGE}]], ids=["at_once", "a_line", "partial"])
@pytest.mark.parametrize("picture", [None, PICTURE])
def test_a_stopped_reply_counts_the_most_it_could_cost_and_the_planner_keeps_working(
    month: Month, before: list[dict[str, object]], picture: str | None,
) -> None:
    month.replies = [month.stopped_after(*before), whole(*ending())]
    dispatch = month.dispatch()

    with pytest.raises(Interrupted):
        run(dispatch, picture)
    usd, pending, incomplete = month.row()

    most_input = PARTIAL_USAGE["prompt_tokens"] + (1120 if picture else 0)
    assert usd > most_input * INPUT_PRICE + month.bodies[0]["max_tokens"] * OUTPUT_PRICE
    assert usd < 0.06
    assert (pending, incomplete) == (0, 0)

    month.is_wanted = True
    assert run(dispatch) == ["wait"]


def test_a_stopped_reply_of_the_planner_that_ships_does_not_pause_the_limit(month: Month) -> None:
    month.replies = [month.stopped_after(LINE), whole(*ending(usage=FINAL_USAGE | {"cost": 0.0002}))]
    dispatch = month.dispatch("openrouter")

    with pytest.raises(Interrupted):
        run(dispatch)
    month.is_wanted = True

    assert run(dispatch) == ["wait"]


def test_stopped_replies_still_reach_the_limit(month: Month) -> None:
    dispatch = month.dispatch()
    stops = 0

    with pytest.raises(OverBudget):
        while stops < 5000:
            month.replies, month.is_wanted = [month.stopped_after()], True
            with pytest.raises(Interrupted):
                run(dispatch)
            stops += 1

    assert month.row()[0] >= 5.0


@pytest.mark.parametrize(("provider", "model"), [
    ("groq", "llama-3.3-70b"), ("openai", "gpt-6"),
])
def test_a_stopped_reply_of_a_model_with_no_known_price_still_pauses_the_limit(
    month: Month, provider: str, model: str | None,
) -> None:
    month.replies = [month.stopped_after(LINE)]
    dispatch = month.dispatch(provider, model)

    with pytest.raises(Interrupted):
        run(dispatch)
    month.is_wanted = True

    assert month.row()[2] == 1
    with pytest.raises(OverBudget):
        run(dispatch)


@pytest.mark.parametrize("provider", ["vercel", "openrouter"])
def test_a_stopped_reply_whose_cost_the_vendor_already_told_counts_that_cost(month: Month, provider: str) -> None:
    month.replies = [month.stopped_after(LINE | {"usage": FINAL_USAGE | {"cost": 0.0002}})]

    with pytest.raises(Interrupted):
        run(month.dispatch(provider, f"google/{LITE}"))

    assert month.row() == (pytest.approx(0.0002), 0, 0)


def test_a_reply_that_came_whole_counts_only_what_it_reported(month: Month) -> None:
    month.replies = [whole(*ending())]

    assert run(month.dispatch()) == ["wait"]
    assert month.row() == (pytest.approx(100 * INPUT_PRICE + 20 * OUTPUT_PRICE), 0, 0)


def test_a_reply_that_came_whole_without_its_usage_counts_its_most(month: Month) -> None:
    month.replies = [whole(*ending(usage=None))]

    assert run(month.dispatch()) == ["wait"]
    usd, _, incomplete = month.row()
    assert usd > 0.001 and incomplete == 0


@pytest.mark.parametrize("failure", [httpx.ConnectError("lost"), 503])
def test_a_request_the_service_never_took_counts_nothing(month: Month, failure: Exception | int) -> None:
    month.replies = [failure, whole(*ending())]

    assert run(month.dispatch()) == ["wait"]
    assert month.row()[0] == pytest.approx(100 * INPUT_PRICE + 20 * OUTPUT_PRICE)


def test_a_reply_that_went_silent_counts_its_most_and_is_sent_again(month: Month) -> None:
    month.replies = [httpx.ReadTimeout("silent"), whole(*ending())]

    assert run(month.dispatch()) == ["wait"]
    assert month.row()[0] > 0.001


def test_each_request_of_a_stopped_turn_is_counted_once(month: Month) -> None:
    cut = [event({"choices": [{"delta": {"content": ""}}]}), *ending("length")]
    month.replies = [lambda: iter(cut), month.stopped_after()]

    with pytest.raises(Interrupted):
        run(month.dispatch())
    second = month.bodies[1]

    assert second["max_tokens"] == MAX_TOKENS_WITH_REASONING
    most_of_the_second = ceiling_of(second).prompt_tokens * INPUT_PRICE + MAX_TOKENS_WITH_REASONING * OUTPUT_PRICE
    reported_by_the_first = 100 * INPUT_PRICE + 20 * OUTPUT_PRICE
    assert month.row()[0] >= most_of_the_second + reported_by_the_first
    assert month.row()[0] < most_of_the_second + 3 * reported_by_the_first


def test_a_refused_request_after_a_cut_reply_counts_only_the_cut_one(month: Month) -> None:
    month.replies = [lambda: iter(ending("length")), 404]

    with pytest.raises(BrainError):
        run(month.dispatch())

    usd, _, incomplete = month.row()
    assert usd < 0.001 and incomplete == 0


@pytest.mark.parametrize("text", ["a b c", "¡Abrí el menú, por favor!", "日本語のメニュー", "🙂" * 50, "\n\n\t{}[]\"'"])
def test_no_text_can_hold_more_tokens_than_its_ceiling(text: str) -> None:
    ceiling = ceiling_of({"messages": [{"role": "user", "content": text}], "max_tokens": 700})

    assert ceiling.prompt_tokens > len(text.encode())
    assert ceiling.completion_tokens == 700


def test_a_picture_counts_as_the_most_tokens_a_picture_takes_and_not_as_its_bytes() -> None:
    content = [{"type": "text", "text": "look"}, {"type": "image_url", "image_url": {"url": PICTURE}}]
    ceiling = ceiling_of({"messages": [{"role": "user", "content": content}], "max_tokens": 700})

    assert MOST_TOKENS_OF_A_PICTURE < ceiling.prompt_tokens < MOST_TOKENS_OF_A_PICTURE + 100


@pytest.mark.parametrize("account", ["key", "gemini"])
@pytest.mark.parametrize("recommendation", ["fast", "balanced", "precise"])
def test_a_stopped_reply_of_every_model_that_is_picked_for_the_person_has_a_bound(account: str, recommendation: str) -> None:
    provider = {"key": "openrouter"}.get(account, account)
    call = Call(provider=provider, model=recommended(account, recommendation) or "", unsettled=[Ceiling(5000, 700)])

    assert (settled(call) or 0.0) > 0.0


def test_a_stopped_reply_on_the_fast_tier_counts_twice_as_much() -> None:
    normal, fast = (Call(provider="openrouter", model="openai/gpt-6.3-astra", unsettled=[Ceiling(5000, 700)],
                         effective_route=route) for route in ("default", "latency"))

    assert settled(normal) == pytest.approx(5000 * 8e-6 + 700 * 40e-6)
    assert settled(fast) == pytest.approx(2 * (5000 * 8e-6 + 700 * 40e-6))


def test_a_request_with_no_known_reply_limit_has_no_bound() -> None:
    call = Call(provider="gemini", model=LITE, unsettled=[Ceiling(100, None)])

    assert ceiling_of({"messages": []}).completion_tokens is None
    assert settled(call) is None


def test_a_call_with_nothing_unsettled_counts_what_it_did_before() -> None:
    reported = Call(provider="gemini", model=LITE, prompt_tokens=10, completion_tokens=2, usage_reported=True)
    silent = Call(provider="anthropic", model="claude-opus-5-5")

    assert settled(reported) == charge(reported)
    assert settled(silent) is None
