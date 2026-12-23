from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from runtime.actions import Action, parse_line
from runtime.aiming import words as aimed
from runtime.clicktrail import PICTURE_NOTE
from runtime.errors import BrainError, Interrupted, OverBudget
from runtime.intelligence import sentinel
from runtime.intelligence.budget import Allowance
from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy, recommended, tier_model
from runtime.intelligence.request import Request
from runtime.intelligence.routing import Routing
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.model_options import LIVE_ROUTE, LIVE_SETUP_ROUTE
from runtime.moving import telling
from runtime.placing import words
from runtime.planner import ChatBrain
from runtime.progress.messages import NO_EFFECT
from runtime.result import STALE
from runtime.revision import STALE_READ
from runtime.watchadvice import WatchNote, is_quiet
from tests.planning.test_adaptive import Gateway

LIVE, PLAIN = "if Ana declines, call Luis", "open the settings"
GAME = "play the game until you win"
QUIET, NEWS = WatchNote("On watch for 9 s.", "", is_quiet=True), WatchNote("On watch for 9 s.", "")
MOVES = f"{PICTURE_NOTE} #1. {telling.MOVES}"


def request(text: str = LIVE, notes: list[str] | None = None) -> Request:
    return Request("en", text, None, [], notes)


def model_of(tmp_path: Path, asked: Request, policy: Policy = Policy(primary="key")) -> str:
    return Routing(policy, tmp_path / "usage", recommended("key", "fast") or "").choose(asked, None, THINKING).model


class Models:
    """Two planners behind one wire: the quick one of a quiet turn and the one of the task."""

    def __init__(self, quick: str, strong: str = "press #1") -> None:
        self.replies, self.asked = {True: quick, False: strong}, []

    def attempt(self, asked: Request) -> Iterator[Action]:
        is_quiet = any(isinstance(note, WatchNote) and note.is_quiet for note in asked.notes or ())
        self.asked.append(is_quiet)
        yield from (parse_line(line) for line in self.replies[is_quiet].split("\n"))


def lines(models: Models, asked: Request, has_a_choice: bool = True) -> list[str]:
    return [action.line() for action in sentinel.Guard().plan(asked, models.attempt, has_a_choice=has_a_choice)]


def test_a_quiet_turn_of_a_watch_stays_with_the_quick_model_while_it_waits() -> None:
    models = Models('wait "Ana answers"')

    assert lines(models, request(notes=[QUIET])) == ['wait "Ana answers"']
    assert models.asked == [True]


@pytest.mark.parametrize("quick", ["press #7", "done", 'answer "She said no"\ndone'])
def test_what_the_quick_model_would_do_is_worked_out_by_the_one_of_the_task(quick: str) -> None:
    models = Models(quick)

    assert lines(models, request(notes=[QUIET])) == ["press #1"]
    assert models.asked == [True, False]


@pytest.mark.parametrize(("notes", "has_a_choice"), [([NEWS], True), (None, True), ([QUIET], False)])
def test_a_turn_with_news_or_with_a_chosen_model_is_asked_once(notes: list[str] | None, has_a_choice: bool) -> None:
    models = Models("press #1")
    lines(models, request(notes=notes), has_a_choice)

    assert len(models.asked) == 1


def test_a_request_that_has_to_act_in_time_takes_the_balanced_model_but_on_quiet_turns(tmp_path: Path) -> None:
    balanced, fast = recommended("key", "balanced"), tier_model("key", FAST)

    assert model_of(tmp_path, request()) == model_of(tmp_path, request(notes=[NEWS])) == balanced != fast
    assert model_of(tmp_path, request(notes=[QUIET])) == model_of(tmp_path, request(PLAIN)) == fast


@pytest.mark.parametrize("account", ["key", "vercel", "gemini"])
def test_only_the_precision_priority_puts_the_dearest_model_on_a_live_request(tmp_path: Path, account: str) -> None:
    balanced, precise = Policy(primary=account), Policy(primary=account, profile="precise")

    assert model_of(tmp_path, request(), balanced) == recommended(account, "balanced")
    assert model_of(tmp_path, request(), precise) == recommended(account, "precise")


@pytest.mark.parametrize("account", ["key", "vercel", "gemini"])
@pytest.mark.parametrize("text", [LIVE, f"{GAME}, and if Ana writes, answer her"])
@pytest.mark.parametrize("profile", ["balanced", "precise"])
def test_a_quiet_turn_takes_the_fast_model_whatever_the_priority(
        tmp_path: Path, account: str, text: str, profile: str) -> None:
    policy = Policy(primary=account, profile=profile)

    assert model_of(tmp_path, request(text, notes=[QUIET]), policy) == tier_model(account, FAST)


def test_with_the_precision_priority_a_quiet_turn_is_paid_at_the_dearest_price_only_to_act(tmp_path: Path) -> None:
    gateway = Gateway(tmp_path / "usage", Policy(primary="key", profile="precise"))
    gateway.dispatch.tier = THINKING
    list(gateway.dispatch.plan("en", LIVE, None, [], notes=[QUIET]))
    gateway.close()

    asked = [json.loads(sent.content) for sent in gateway.requests]

    assert [body["model"] for body in asked] == [tier_model("key", FAST), recommended("key", "precise")]
    assert ["service_tier" in body for body in asked] == [False, True]


def test_an_activity_on_what_moves_keeps_the_model_that_answers_first_unless_it_is_on_watch(tmp_path: Path) -> None:
    fast, balanced = tier_model("key", FAST), recommended("key", "balanced")

    assert model_of(tmp_path, request(GAME, notes=[MOVES])) == fast
    assert model_of(tmp_path, request(GAME, notes=[NEWS, MOVES])) == balanced
    assert model_of(tmp_path, request(notes=[MOVES])) == balanced
    assert model_of(tmp_path, request("I'm playing a game: if Ana writes, answer her", notes=[MOVES])) == balanced


def test_places_worked_out_on_this_mac_are_chosen_from_by_the_model_that_answers_first(tmp_path: Path) -> None:
    placed = f"{MOVES} {words.COMES_DOWN.format(columns=10, rows=20, left=0, right=320)}"

    ways = f"{MOVES} {aimed.HOLDS.format(middle='660 630', number=9)}"

    assert model_of(tmp_path, request(notes=[placed])) == tier_model("key", FAST)
    assert model_of(tmp_path, request(notes=[ways])) == tier_model("key", FAST)


def test_the_choice_of_the_person_wins_for_a_live_request(tmp_path: Path) -> None:
    assert model_of(tmp_path, request(), Policy(primary="key", profile="fast")) == recommended("key", "fast")


@pytest.mark.parametrize(("history", "notes", "route"), [
    (["press #1", "press #2"], None, LIVE_SETUP_ROUTE),
    (["press #1", "press #2"], [NEWS], LIVE_ROUTE),
    ([f"press #1   -> {STALE}: {STALE_READ}"], None, LIVE_ROUTE),
    ([f"press #1   -> {STALE}: {STALE_READ}", "press #2", "press #3", "press #4"], None, LIVE_SETUP_ROUTE),
])
def test_a_live_task_is_only_in_a_hurry_on_watch_or_after_a_line_that_came_late(
        tmp_path: Path, history: list[str], notes: list[str] | None, route: str) -> None:
    routing = Routing(Policy(primary="key"), tmp_path / "usage", recommended("key", "fast") or "")

    assert routing.choose(replace(request(notes=notes), history=history), None, THINKING).category == route


def test_a_rescue_does_not_put_a_weaker_model_on_a_request_that_has_to_act_in_time(tmp_path: Path) -> None:
    balanced, precise = recommended("key", "balanced") or "", recommended("key", "precise")
    routing = Routing(Policy(primary="key", profile="precise"), tmp_path / "usage", recommended("key", "fast") or "")

    assert routing.choose(request(), balanced, THINKING).model == precise


def _lines_of_turns(guard: sentinel.Guard, quick: list[str | None]) -> list[str]:
    """What each quiet turn runs, with a quick model that says each of `quick` in turn, None for a broken reply."""
    replies = iter(quick)

    def attempt(asked: Request) -> Iterator[Action]:
        said = next(replies) if is_quiet(asked.notes) else "press #1"
        if said is None:
            raise BrainError("the reply was cut at its limit")
        yield from filter(None, (parse_line(said),))

    turns = [guard.plan(request(notes=[QUIET]), attempt, has_a_choice=True) for _ in quick]

    return [" ".join(action.line() for action in turn) for turn in turns]


def test_a_quick_model_that_gives_no_line_once_waits_on_and_is_replaced_by_the_one_of_the_task_when_it_goes_on() -> None:
    assert _lines_of_turns(sentinel.Guard(), [None, None, None]) == ["wait", "press #1", "wait"]
    assert _lines_of_turns(sentinel.Guard(), ["", ""]) == ["wait", "press #1"]


def test_a_reply_of_the_quick_model_makes_up_for_an_earlier_one_that_broke() -> None:
    assert _lines_of_turns(sentinel.Guard(), [None, "wait", None, "wait"]) == ["wait"] * 4


@pytest.mark.parametrize("error", [Interrupted("stopped"), OverBudget("the month is spent")])
def test_a_stop_or_a_spent_budget_ends_a_quiet_turn_too(error: BrainError) -> None:
    def attempt(asked: Request) -> Iterator[Action]:
        raise error
        yield

    with pytest.raises(type(error)):
        list(sentinel.Guard().plan(request(notes=[QUIET]), attempt, has_a_choice=True))


@pytest.mark.parametrize(("notes", "thinks"), [([NEWS], True), ([QUIET], False)])
def test_the_model_that_keeps_watch_never_thinks(tmp_path: Path, notes: list[str], thinks: bool) -> None:
    primary = ChatBrain("openrouter", api_key="fake")
    controls = Controls(Policy(primary="key"), Allowance(tmp_path / "usage"), Measurement(Store(tmp_path / "usage")),
                        lambda: True)
    dispatch = VisualDispatch(primary, controls)

    dispatch._route(primary, replace(request(notes=notes), history=["press #1", NO_EFFECT]))
    controls.measurement.close()
    primary.http.close()

    assert primary.limited_reasoning is thinks
