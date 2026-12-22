"""An open-ended activity is a task for the planner, never one press on one control."""
import os

import pytest
import yaml

from runtime.fast import Router
from runtime.lang import ROOT
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from runtime.routing import activity_like, activity_message, split_open_and_activity
from tests.support.live_fakes import FakeExecutor, FakeSession, screen as screen

TASK_FILE = os.path.join(ROOT, "data", "eval", "agent_tasks.yaml")


def _router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None,
                  is_folder=lambda path: False)


ACTIVITIES = [
    ("es", "jugá al ajedrez"),
    ("es", "jugar una partida"),
    ("es", "dibujá una casa"),
    ("es", "pintá un paisaje"),
    ("es", "escribí un ensayo"),
    ("es", "organizá estos archivos"),
    ("es", "señalame cómo jugar al ajedrez"),
    ("en", "play chess"),
    ("en", "draw a house"),
    ("en", "write an essay"),
    ("en", "organize these files"),
]

COMMANDS = [
    ("es", "apretá jugar"),
    ("es", "abrí Ajedrez"),
    ("en", "click play"),
    ("en", "open Chess"),
]

# A request that opens something and then plays, draws or makes in it is an activity too, even
# when the opening would otherwise look like one command on one control.
OPEN_ACTIVITIES = [
    ("es", "abrí el Ajedrez, empezá una partida nueva contra la computadora y hacé al menos tres "
           "jugadas; decime cuántas jugadas hiciste"),
    ("es", "abrí chess.com, jugá contra la computadora y hacé al menos tres jugadas; decime cuántas "
           "jugadas hiciste"),
    ("es", "abrí la página de tres en línea, jugá contra la computadora y hacé al menos tres "
           "jugadas; decime cuántas jugadas hiciste"),
    ("es", "abrí Freeform, creá un tablero nuevo y hacé tres trazos en el lienzo; decime cuántos "
           "trazos hiciste"),
    ("es", "abrí Excalidraw y hacé tres trazos en el lienzo; decime cuántos trazos hiciste"),
    ("es", "abrí el Ajedrez, empezá una partida nueva y hacé tres jugadas"),
    ("es", "abrí Freeform y dibujá tres trazos"),
    ("es", "escribí un poema sobre el mar"),
    ("es", "jugá una partida de ajedrez"),
    ("es", "dibujá una casa"),
    ("es", "pintá un paisaje"),
    ("en", "open Chess, start a new game against the computer and make at least three moves; tell "
           "me how many moves you made"),
    ("en", "open chess.com, play against the computer and make at least three moves; tell me how "
           "many moves you made"),
    ("en", "open the tic-tac-toe page, play against the computer and make at least three moves; "
           "tell me how many moves you made"),
    ("en", "open Freeform, create a new board and make three strokes on the canvas; tell me how "
           "many strokes you made"),
    ("en", "open Excalidraw and make three strokes on the canvas; tell me how many strokes you made"),
    ("en", "write a poem about the sea"),
    ("en", "play a game of chess"),
    ("en", "draw a house"),
    ("en", "paint a landscape"),
]

# A bounded request that asks for one thing and puts it somewhere is a task, never an activity,
# and a plain open of one named thing is neither.
BOUNDED_TASKS = [
    ("es", "buscá en qué año nació Ada Lovelace y escribilo acá"),
    ("es", "buscá una receta de pizza y pegala en una nota"),
    ("es", "andá a Wikipedia, averiguá en qué año nació Ada Lovelace y escribí el año acá donde estás"),
    ("es", "buscá un poema de Borges"),
    ("es", "abrí la canción y escuchala"),
    ("es", "abrí el cuento y leelo"),
    ("es", "abrí la Calculadora y calculá 27 por 43"),
    ("es", "abrí la partida guardada"),
    ("es", "abrí el poema.txt"),
    ("es", "abrí example.com"),
    ("es", "abrí example.com y volvé atrás"),
    ("es", "apretá jugar"),
    ("es", "abrí el Ajedrez"),
    ("en", "find out what year Ada Lovelace was born and write it here"),
    ("en", "search for a pizza recipe and paste it into a note"),
    ("en", "look up the capital of France and put it in a note"),
    ("en", "find the poem and copy it"),
    ("en", "open the song and play it"),
    ("en", "open the story and read it"),
    ("en", "open the saved game"),
    ("en", "open the game and watch it"),
    ("en", "read the article and tell me"),
    ("en", "open the puzzle"),
    ("en", "click play"),
    ("en", "open Chess"),
]


@pytest.mark.parametrize(("code", "text"), OPEN_ACTIVITIES)
def test_an_open_then_activity_request_names_an_activity(code: str, text: str) -> None:
    assert activity_like(text, code)


# A clause that looks something up is the command the opening asked for, not an activity that
# starts in the opened app.
LOOKUP_CLAUSES = [
    ("es", "abrí el navegador y buscá una partida"),
    ("en", "open the reader and search for a poem"),
]

# A dot between two letters belongs to a host name, so it is not a clause boundary.
HOST_NAMES = [
    ("es", "abrí ejemplo.poema.com"),
    ("en", "open example.poem.com"),
]

# A request that starts an activity and then saves or copies something is still that activity.
ACTIVITIES_THAT_SAVE = [
    ("es", "dibujá una casa y guardá una copia"),
    ("en", "draw a house and save a copy"),
]

SPLIT_HOST_NAMES = [
    ("es", "abrí chess.com, jugá contra la computadora y hacé al menos tres jugadas"),
    ("en", "open chess.com, play against the computer and make at least three moves"),
]


@pytest.mark.parametrize(("code", "text"), LOOKUP_CLAUSES)
def test_a_lookup_clause_after_an_opening_is_not_an_activity(code: str, text: str) -> None:
    assert not activity_like(text, code)


@pytest.mark.parametrize(("code", "text"), HOST_NAMES)
def test_a_dot_inside_a_host_name_is_not_a_clause_boundary(code: str, text: str) -> None:
    assert not activity_like(text, code)


@pytest.mark.parametrize(("code", "text"), ACTIVITIES_THAT_SAVE)
def test_an_activity_that_also_saves_something_is_still_an_activity(code: str, text: str) -> None:
    assert activity_like(text, code)


@pytest.mark.parametrize(("code", "text"), SPLIT_HOST_NAMES)
def test_a_host_name_travels_whole_into_the_opening_it_belongs_to(code: str, text: str) -> None:
    parts = split_open_and_activity(text, code)

    assert parts is not None
    opening, activity = parts
    assert opening.endswith("chess.com") and not activity.startswith("com")


@pytest.mark.parametrize(("code", "text"), BOUNDED_TASKS)
def test_a_bounded_lookup_put_or_a_plain_open_is_not_an_activity(code: str, text: str) -> None:
    assert not activity_like(text, code)


def _tagged_requests(*tags: str) -> list[tuple[str, str]]:
    """Every request of the shipped tasks carrying one of these tags, in both languages."""
    with open(TASK_FILE, encoding="utf-8") as stream:
        tasks = yaml.safe_load(stream) or []

    return [(code, text) for task in tasks if set(tags) & set(task.get("tags") or [])
            for code, text in (task.get("say") or {}).items()]


def test_every_shipped_task_that_turns_or_draws_names_an_activity() -> None:
    requests = _tagged_requests("turns", "draw")
    missed = [text for code, text in requests if not activity_like(text, code)]

    assert requests
    assert not missed, f"these shipped requests are not routed as activities: {missed}"


@pytest.mark.parametrize(("code", "text"), ACTIVITIES)
def test_an_open_ended_activity_is_a_task(code: str, text: str) -> None:
    router = _router()
    steps = router.parse(text, code, final=True)

    assert activity_like(text, code)
    assert router.task_like(text, code)
    assert router.is_task(steps, text, code)


@pytest.mark.parametrize(("code", "text"), COMMANDS)
def test_a_plain_command_on_one_control_is_not_a_task(code: str, text: str) -> None:
    router = _router()
    steps = router.parse(text, code, final=True)

    assert not activity_like(text, code)
    assert not router.task_like(text, code)
    assert not router.is_task(steps, text, code)


class RecordingCloud(FakeSession):
    def __init__(self) -> None:
        super().__init__()
        self.turns: list = []

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None, first_plan=None, sight=False, first_picture=None):
        self.turns.append(max_rounds)
        report = super().handle(transcript, lang, t0, history, first_snap, forbid, look, permit, max_rounds,
                                first_plan, sight, first_picture)
        report.finished = True
        return report


def _live(cloud) -> tuple[LiveCommand, FakeExecutor, FakeSession, list]:
    local, executor, notes = FakeSession(), FakeExecutor(), []
    live = LiveCommand(local, executor, router=_router(), log=lambda *_: None, cloud=cloud,
                       decide=notes.append)
    return live, executor, local, notes


@pytest.mark.parametrize(("code", "text"), ACTIVITIES)
def test_an_activity_goes_to_the_planner_with_the_long_budget(code: str, text: str) -> None:
    cloud = RecordingCloud()
    live, executor, local, notes = _live(cloud)
    try:
        live.finish(text, code)
    finally:
        live.close()

    assert local.calls == []                       # the local selector never claims an activity
    assert executor.ran == []                      # nothing is pressed on the way to the plan
    assert cloud.calls == [(text, [])]
    assert isinstance(cloud.turns[-1], AutomaticTurns) and cloud.turns[-1].initial == 16
    assert notes[-1]["intent"] == "task" and notes[-1]["route"] == "cloud"


@pytest.mark.parametrize(("code", "text"), ACTIVITIES)
def test_an_activity_without_a_planner_says_so_and_presses_nothing(code: str, text: str) -> None:
    live, executor, local, _ = _live(None)
    try:
        report = live.finish(text, code)
    finally:
        live.close()

    assert executor.ran == [] and local.calls == []
    assert report.error == activity_message(code)


WORKED_OUT = [
    ("es", "Adiviná la palabra de cinco letras antes de quedarte sin intentos"),
    ("es", "adivinar el número secreto"),
    ("es", "Descifrá el código de cuatro colores"),
    ("es", "deducí quién fue con las pistas"),
    ("es", "salí del laberinto"),
    ("en", "Guess the five letter word before you run out of tries"),
    ("en", "figure out the secret number"),
    ("en", "decipher the four colour code"),
    ("en", "get out of the maze"),
]


@pytest.mark.parametrize(("code", "text"), WORKED_OUT)
def test_a_request_to_work_something_out_is_an_activity(code: str, text: str) -> None:
    assert activity_like(text, code)
