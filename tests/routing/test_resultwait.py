import time
from types import SimpleNamespace

import pytest

from runtime.liveresults import ResultNavigation
from runtime.snapshot import Element, Snapshot
from tests.commands.test_ordinal_open import open_first
from tests.support.live_fakes import FakeExecutor


class Screens(ResultNavigation):
    def __init__(self, first: Snapshot, second: Snapshot | None = None) -> None:
        self.session = SimpleNamespace(reader=self)
        self.ex = FakeExecutor()
        self._player_origin = None
        self._player_destination = ""
        self.first = first
        self.second = second
        self.waits = []
        self.log = lambda message: None

    def _read_fresh(self) -> Snapshot:
        return self.first

    def _front_url(self) -> None:
        return None

    def pump(self, seconds: float) -> None:
        self.waits.append(seconds)
        if self.second:
            self.first, self.second = self.second, None
        else:
            self.ex.stop.set()


def rows(bundle: str, web: bool = False) -> Snapshot:
    row = Element(1, "AXRow", "row", "First item", frame=[1, 1, 80, 10], in_web=web)
    return Snapshot(app={"bundle_id": bundle, "pid": 1}, elements=[row])


def test_visible_native_rows_do_not_wait_for_page_links() -> None:
    navigation = Screens(rows("test.editor"))
    navigation._nth_result(open_first(), "en", time.perf_counter())

    assert navigation.waits == []
    assert navigation.ex.ran == ["open #1"]


@pytest.mark.parametrize("bundle,web", [("com.apple.Safari", False), ("test.embedded", True)])
def test_page_rows_wait_for_links_and_never_dispatch_after_cancellation(bundle: str, web: bool) -> None:
    navigation = Screens(rows(bundle, web))
    navigation._nth_result(open_first(), "en", time.perf_counter())

    assert len(navigation.waits) == 1
    assert navigation.ex.ran == []


def test_native_list_can_arrive_after_an_empty_snapshot() -> None:
    navigation = Screens(Snapshot(app={"bundle_id": "test.editor"}), rows("test.editor"))
    navigation._nth_result(open_first(), "en", time.perf_counter())

    assert len(navigation.waits) == 1
    assert navigation.ex.ran == ["open #1"]
