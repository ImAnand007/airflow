import threading

import pytest

from runtime.actions import parse_line
from runtime.mcp.cancellation import Cancellation
from runtime.mcp.facade import ServiceFacade
from runtime.result import STALE
from runtime.revision import STALE_READ
from tests.protocol.test_mcp_identity import (
    FakeExecutor,
    FakeLive,
    FakeService,
    MutableReader,
    call_act,
    element_id,
    page,
)
from tests.support import axfakes as F


class ControlReader(MutableReader):
    def __init__(self, ax: F.CountingAX) -> None:
        super().__init__(ax)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.is_blocking = False
        self.is_failing = False

    def front(self) -> dict:
        if self.is_failing:
            raise RuntimeError("screen read failed")
        return super().front()

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        if self.is_blocking:
            self.entered.set()
            assert self.release.wait(3.0)
        return super().window(pid, limits)


def make_control_facade() -> tuple[ServiceFacade, ControlReader, FakeExecutor]:
    reader = ControlReader(F.CountingAX(page()))
    executor = FakeExecutor()
    live = FakeLive(reader, executor)
    facade = ServiceFacade(FakeService(live), mode="act")
    return facade, reader, executor


def test_a_failed_fresh_observation_invalidates_the_previous_observation_on_an_unchanged_tree() -> None:
    facade, reader, executor = make_control_facade()
    go = element_id(facade.observe(False).text, "Go")
    reader.is_failing = True

    with pytest.raises(RuntimeError):
        facade.observe(False)

    reader.is_failing = False
    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []


def test_stop_after_a_batch_invalidates_the_post_batch_observation_on_an_unchanged_tree() -> None:
    facade, _, executor = make_control_facade()
    first = element_id(facade.observe(False).text, "Go")
    result = call_act(facade, [f"press #{first}"], observe_after=True)
    go = element_id(result["content"][1]["text"], "Go")
    facade.stop()

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == [f"press #{first}"]


@pytest.mark.parametrize("invalidation", ["stop", "failed observation"])
def test_invalidation_keeps_a_targetless_line_runnable(invalidation: str) -> None:
    facade, reader, executor = make_control_facade()
    go = element_id(facade.observe(False).text, "Go")
    if invalidation == "stop":
        facade.stop()
    else:
        reader.is_failing = True
        with pytest.raises(RuntimeError):
            facade.observe(False)
        reader.is_failing = False

    targeted = facade.act(parse_line(f"press #{go}"), "en")
    targetless = facade.act(parse_line("key cmd+f"), "en")

    assert targeted.status == STALE
    assert targeted.detail == STALE_READ
    assert targetless.is_ok is True
    assert executor.ran == ["key cmd+f"]


def test_stop_during_an_in_flight_observation_does_not_track_its_old_ids() -> None:
    facade, reader, executor = make_control_facade()
    go = element_id(facade.observe(False).text, "Go")
    reader.is_blocking = True
    observed_text: list[str] = []

    def read_again() -> None:
        observed_text.append(facade.observe(False).text)

    observer = threading.Thread(target=read_again)
    observer.start()
    assert reader.entered.wait(2.0)

    stopper = threading.Thread(target=facade.stop)
    stopper.start()
    stopper.join(2.0)
    assert not stopper.is_alive()

    reader.release.set()
    observer.join(3.0)
    assert not observer.is_alive()
    assert observed_text and go == element_id(observed_text[0], "Go")

    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.status == STALE
    assert outcome.detail == STALE_READ
    assert executor.ran == []


def test_a_fresh_observation_started_after_stop_is_remembered_despite_the_older_in_flight_one() -> None:
    facade, reader, executor = make_control_facade()
    reader.is_blocking = True
    old_text: list[str] = []
    new_text: list[str] = []

    def observe_old() -> None:
        old_text.append(facade.observe(False).text)

    def observe_new() -> None:
        new_text.append(facade.observe(False).text)

    old_observer = threading.Thread(target=observe_old)
    old_observer.start()
    assert reader.entered.wait(2.0)

    stopper = threading.Thread(target=facade.stop)
    stopper.start()
    stopper.join(2.0)
    assert not stopper.is_alive()

    reader.is_blocking = False
    reader.ax.nodes["go"]["AXTitle"] = "Moved"
    new_observer = threading.Thread(target=observe_new)
    new_observer.start()
    reader.release.set()
    old_observer.join(3.0)
    new_observer.join(3.0)
    assert not old_observer.is_alive()
    assert not new_observer.is_alive()
    assert old_text and new_text

    go = element_id(new_text[0], "Moved")
    outcome = facade.act(parse_line(f"press #{go}"), "en")

    assert outcome.is_ok is True
    assert executor.ran == [f"press #{go}"]


def test_a_failed_older_observation_does_not_invalidate_a_newer_observation() -> None:
    cancellation = Cancellation()
    events: list[str] = []
    old = cancellation.capture_observation()
    cancellation.stop(None, lambda: events.append("stop"))
    new = cancellation.capture_observation()

    cancellation.discard_observation(old, lambda: events.append("stale failure"))
    kept = cancellation.keep_observation(new, lambda: events.append("remembered"))

    assert kept is True
    assert events == ["stop", "remembered"]
