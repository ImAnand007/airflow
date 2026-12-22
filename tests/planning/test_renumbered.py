from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime import screencache
from runtime import target as command_target
from runtime.desktopstate import NotificationMetadata
from tests.planning.test_session_revisions import Brain, Hands, RecordingSession
from tests.support.revisions import WINDOW, Reader, Streams, counting_ax


@pytest.fixture(autouse=True)
def clean_target() -> Iterator[None]:
    command_target.clear()
    yield
    command_target.clear()


@pytest.mark.parametrize(("is_strict", "ran"), [(False, ["focus #2", "press #3"]), (True, ["focus #2"])])
def test_the_rest_of_a_reply_follows_its_controls_to_the_numbers_of_a_newer_read(
        is_strict: bool, ran: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    streams, ax, hands = Streams(), counting_ax(), Hands()

    def insert_while_planning(call: int) -> None:
        if call == 1:
            ax.nodes["new"] = {**ax.nodes["go"], "AXTitle": "Arrived"}
            ax.nodes["window"]["AXChildren"].insert(0, "new")
            streams.latest().emit("AXTitleChanged", NotificationMetadata(window=WINDOW))

    session = RecordingSession(Brain(["focus #1\npress #2"], insert_while_planning), hands, Reader(ax), max_rounds=1,
                               settle_s=0.0, log=lambda *_: None,
                               watch_factory=lambda: screencache.ScreenCache(make_observer=streams))

    report = session.handle("press the cancel button", "en")

    assert hands.ran == ran
    assert report.stale_dropped == int(is_strict)
