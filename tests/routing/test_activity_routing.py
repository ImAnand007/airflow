"""An open-ended activity is a task for the planner, never one press on one control."""
import pytest

from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from runtime.routing import activity_like, activity_message
from tests.support.live_fakes import FakeExecutor, FakeSession, screen as screen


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
