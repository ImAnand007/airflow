"""The opening of a compound request runs at once; its activity is one planner task."""
import pytest

from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from runtime.ownplanner import NEEDS_MODEL
from runtime.routing import activity_message
from tests.support.live_fakes import FakeExecutor, FakeSession

APPS = {"ajedrez": "/Applications/Chess.app", "chess": "/Applications/Chess.app"}

COMPOUND = [
    ("es", "abrí Ajedrez y jugá las dos primeras jugadas con las blancas",
     "jugá las dos primeras jugadas con las blancas"),
    ("en", "open Chess and play a game", "play a game"),
]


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


def _router() -> Router:
    return Router(apps_index=lambda: APPS, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)


@pytest.mark.parametrize(("code", "text", "activity"), COMPOUND)
def test_the_whole_compound_request_is_one_task(code: str, text: str, activity: str) -> None:
    cloud, notes, executor = RecordingCloud(), [], FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=_router(), log=lambda *_: None, cloud=cloud, decide=notes.append)
    try:
        live.finish(text, code)
    finally:
        live.close()

    assert executor.ran == []                          # the open is not run on its own: the planner gets it all
    assert cloud.calls == [(text, [])]
    assert isinstance(cloud.turns[-1], AutomaticTurns) and cloud.turns[-1].initial == 16
    assert notes[-1]["intent"] == "task" and notes[-1]["route"] == "cloud"


@pytest.mark.parametrize(("code", "text", "activity"), COMPOUND)
def test_the_app_still_opens_when_there_is_no_escalation_planner(code: str, text: str, activity: str) -> None:
    executor = FakeExecutor()
    errors: list[dict[str, str]] = []
    live = LiveCommand(FakeSession(), executor, router=_router(), log=lambda *_: None, cloud=None, decide=lambda *_: None,
                       on_event=lambda kind, data: errors.append(data) if kind == "error" else None)
    try:
        report = live.finish(text, code)
    finally:
        live.close()

    assert executor.ran == ['open_app "Chess"']
    assert report.error == activity_message(code)
    assert errors == [{"message": activity_message(code), "reason": NEEDS_MODEL}]
