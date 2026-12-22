"""A request that opens something and then starts an activity splits into an open and a task."""
import pytest

from runtime.fast import BRAIN, READY, Router, Step
from runtime.lang import fold
from runtime.live import LiveCommand
from runtime.routing import phrases
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

APPS = {"ajedrez": "/Applications/Chess.app", "chess": "/Applications/Chess.app"}

COMPOUND = [
    ("es", "abrí Ajedrez y jugá las dos primeras jugadas con las blancas",
     "jugá las dos primeras jugadas con las blancas"),
    ("es", "abrí Ajedrez, jugá al ajedrez", "jugá al ajedrez"),
    ("es", "abrí Ajedrez y después jugá al ajedrez", "jugá al ajedrez"),
    ("es", "abrí Ajedrez luego jugá al ajedrez", "jugá al ajedrez"),
    ("es", "abrí Ajedrez entonces jugá al ajedrez", "jugá al ajedrez"),
    ("en", "open Chess and play a game", "play a game"),
    ("en", "open Chess, play a game", "play a game"),
    ("en", "open Chess and then play a game", "play a game"),
    ("en", "open Chess then play a game", "play a game"),
]

UNCHANGED = [
    ("es", "abrí Ajedrez"),
    ("es", "abrí el juego"),
    ("es", "apretá jugar"),
    ("es", "abrí Ajedrez y Notas"),
    ("en", "open Chess"),
    ("en", "open the puzzle"),
    ("en", "click play"),
]


def _router() -> Router:
    return Router(apps_index=lambda: APPS, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)


def _as_task(steps: list, text: str, code: str, cloud=None) -> list:
    live = LiveCommand(FakeSession(), FakeExecutor(), router=_router(), log=lambda *_: None, cloud=cloud,
                       decide=lambda *_: None)
    try:
        return live._as_task(steps, text, code)
    finally:
        live.close()


@pytest.mark.parametrize(("code", "text", "activity"), COMPOUND)
def test_an_open_joined_to_an_activity_is_one_open_step_and_one_task(code: str, text: str, activity: str) -> None:
    router = _router()
    steps = router.parse(text, code, final=True)

    assert len(steps) == 2
    assert steps[0].intent == "open" and steps[0].status == READY
    assert steps[0].line == 'open_app "Chess"'
    assert steps[1].intent == "task" and steps[1].status != READY
    assert steps[1].text == activity
    assert router.is_task(steps, text, code)


@pytest.mark.parametrize(("code", "text", "activity"), COMPOUND)
def test_the_whole_compound_request_is_planned_as_one_task(code: str, text: str, activity: str) -> None:
    steps = _router().parse(text, code, final=True)

    planned = _as_task(steps, text, code, cloud=FakeSession())

    assert [step.intent for step in planned] == ["task"]
    assert planned[0].status == BRAIN and planned[0].text == text


@pytest.mark.parametrize(("code", "text"), UNCHANGED)
def test_a_plain_open_or_one_control_stays_a_single_step(code: str, text: str) -> None:
    router = _router()
    steps = router.parse(text, code, final=True)

    assert len(steps) == 1
    assert not router.is_task(steps, text, code)


def test_an_activity_noun_after_an_open_verb_does_not_split() -> None:
    router = _router()

    steps = router.parse("abrí el juego y la partida", "es", final=True)

    assert all(step.intent != "task" for step in steps)


def test_a_task_with_a_clause_already_run_plans_the_rest_as_one_task() -> None:
    router = FakeRouter({})
    router.tasks = True
    live = LiveCommand(FakeSession(), FakeExecutor(), router=router, log=lambda *_: None, cloud=FakeSession(),
                       decide=lambda *_: None)
    steps = [Step(0, "other", BRAIN, None, "do the first thing"),
             Step(1, "other", BRAIN, None, "do the second thing")]
    live.fired = {0: "@brain"}
    try:
        planned = live._as_task(steps, "do the first thing and then the second", "en")
    finally:
        live.close()

    assert [step.intent for step in planned] == ["task"]
    assert planned[0].index == 1


@pytest.mark.parametrize(("code", "verb", "noun"), [("es", "jugá", "partida"), ("en", "play", "puzzle")])
def test_the_pack_keeps_activity_verbs_apart_from_activity_nouns(code: str, verb: str, noun: str) -> None:
    spoken = phrases(code)

    assert (fold(verb),) in spoken.activity_verbs
    assert (fold(noun),) not in spoken.activity_verbs
    assert (fold(noun),) in spoken.activity
    assert (fold(verb),) in spoken.activity


@pytest.mark.parametrize(("code", "text"), [
    ("es", 'Agendá "Dentista" el 18 de marzo, de 15:00 a 16:30'),
    ("en", 'Schedule "Dentist" on March 18, from 15:00 to 16:30'),
])
def test_a_request_reaches_the_planner_as_it_was_written(code: str, text: str) -> None:
    steps = _router().parse(text, code, final=True)

    assert [step.text for step in steps] == [text]
