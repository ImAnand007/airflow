from runtime.live import LiveCommand
from tests.routing.test_activity_routing import _router
from tests.support.live_fakes import FakeExecutor, FakeSession, screen as screen


def test_a_task_the_planner_left_undone_is_not_handed_to_the_local_selector() -> None:
    local, cloud, executor, notes = FakeSession(), FakeSession(), FakeExecutor(), []
    live = LiveCommand(local, executor, router=_router(), log=lambda *_: None, cloud=cloud, decide=notes.append)
    try:
        live.finish("jugá una partida", "es")
    finally:
        live.close()

    assert cloud.calls and local.calls == []
    assert local.looks == 0 and executor.ran == []
    assert notes[-1]["intent"] == "task" and notes[-1]["route"] == "cloud"
