from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.effects import Effect
from runtime.executor import DONE, Result
from runtime.safety import StopFlag
from runtime.snapshot import Snapshot
from tests.support.settling import APP, BROWSER_APP, PAGE_URL, Brain, Reader, ReplanSession, Watch, snapshot


class TypedHands:
    dry_run = False

    def __init__(self, results: list[Result], events: list[tuple[str, str]]) -> None:
        self.stop, self.ran, self.labels = StopFlag(), [], []
        self.results, self.events = list(results), events

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        self.events.append(("run", action.line()))
        target = snap.get(action.target) if action.target is not None else None
        self.labels.append(target.label if target is not None else "")
        if self.results:
            result = self.results.pop(0)
            return replace(result, action=action.line())

        return Result(DONE, action.line(), effect=Effect.VERIFIED)


class EventReader(Reader):
    def __init__(self, events: list[tuple[str, str]]) -> None:
        super().__init__()
        self.events = events

    def pump(self, seconds: float) -> None:
        self.events.append(("pump", f"{seconds:.2f}"))
        super().pump(seconds)


def run_chain(reply: str, results: list[Result], snapshots: list[Snapshot], *,
              watch: Watch | None = None, app: dict = APP, url: str | None = None
              ) -> tuple[ReplanSession, TypedHands, EventReader, list[tuple[str, str]], object]:
    events: list[tuple[str, str]] = []
    reader = EventReader(events)
    hands = TypedHands(results, events)
    session = ReplanSession(Brain([reply, "done"]), hands, reader, watch=watch, snapshots=snapshots,
                            app=app, url=url)
    report = session.handle("do the thing", "en")

    return session, hands, reader, events, report


def test_a_verified_targeted_chain_line_skips_the_blind_wait_and_still_checks_fresh() -> None:
    first = snapshot(labels=("Save", "Delete"))
    second = snapshot(labels=("Save", "Delete"))
    second.texts = ["After first"]
    final = snapshot(labels=("Save", "Delete"))
    final.texts = ["After second"]
    results = [Result(DONE, "press #1", effect=Effect.VERIFIED),
               Result(DONE, "press #2", effect=Effect.VERIFIED)]
    session, hands, _, events, report = run_chain(
        "press #1\npress #2\ndone", results, [first, second, final])

    assert hands.ran == ["press #1", "press #2"]
    assert report.finished and session.snapshot_reads >= 3
    first_run = events.index(("run", "press #1"))
    second_run = events.index(("run", "press #2"))
    assert not any(kind == "pump" for kind, _ in events[first_run:second_run])
    assert any(kind == "pump" for kind, _ in events[second_run:])


def test_a_verified_untargeted_chain_line_skips_the_watch_and_blind_wait() -> None:
    watch = Watch("quiet", sleeps=(0.08,))
    results = [Result(DONE, "press #1", effect=Effect.VERIFIED),
               Result(DONE, "key cmd+s", effect=Effect.VERIFIED)]
    _, hands, reader, _, _ = run_chain(
        "press #1\nkey cmd+s", results, [snapshot(), snapshot(labels=("Ok", "Changed"))], watch=watch)

    assert hands.ran == ["press #1", "key cmd+s"]
    assert watch.asked == [] and reader.pumps == []


def test_a_verified_targeted_chain_line_still_revalidates_the_target() -> None:
    first = snapshot(labels=("Save", "Delete"))
    changed = snapshot(labels=("Save", "Cancel"))
    results = [Result(DONE, "press #1", effect=Effect.VERIFIED)]
    session, hands, _, _, report = run_chain(
        "press #1\npress #2\ndone", results, [first, changed, changed, changed])

    assert hands.ran == ["press #1"]
    assert report.stale_dropped == 1 and session.snapshot_reads >= 2


def test_an_unverified_targeted_chain_wait_is_recorded() -> None:
    first = snapshot(labels=("Save", "Delete"))
    second = snapshot(labels=("Save", "Delete"))
    results = [Result(DONE, "press #1"), Result(DONE, "press #2")]
    session, hands, reader, _, report = run_chain(
        "press #1\npress #2\ndone", results, [first, second, second, second])

    assert hands.ran == ["press #1", "press #2"] and session.snapshot_reads >= 2
    assert reader.pumps[0] == pytest.approx(0.08)
    assert report.settle_ms == [pytest.approx(0.08)]


def test_a_detail_marker_does_not_skip_a_round_settle() -> None:
    watch = Watch("quiet", sleeps=(0.08,))
    results = [Result(DONE, "press #1", "selected"), Result(DONE, "done")]
    _, _, reader, _, report = run_chain("press #1", results, [snapshot()], watch=watch)

    assert report.finished and watch.asked and reader.pumps == [0.08]


def test_a_verified_match_does_not_skip_the_final_completion_check() -> None:
    first = snapshot(labels=("Save",))
    second = snapshot(labels=("Save",))
    second.texts = ["Changed"]
    results = [Result(DONE, "press #1", effect=Effect.VERIFIED)]
    _, hands, _, events, report = run_chain("press #1\ndone", results, [first, second, second])

    assert hands.ran == ["press #1"] and report.finished
    assert any(kind == "pump" for kind, _ in events)


def test_a_watch_round_reports_the_time_it_really_waited() -> None:
    watch = Watch("silent", sleeps=(0.3,))
    results = [Result(DONE, "press #1"), Result(DONE, "done")]
    _, _, reader, _, report = run_chain("press #1", results, [snapshot()], watch=watch)

    assert report.settle_ms == [pytest.approx(sum(reader.pumps))]


@pytest.mark.parametrize("case", ["navigation", "browser", "modal"])
def test_an_element_free_chain_never_uses_the_old_watch_for_an_unsafe_action(case: str) -> None:
    watch = Watch("quiet")
    first = snapshot(labels=("Ok",))
    reply, app, url = 'open_app "Notes"\nkey cmd+s\ndone', APP, None
    if case == "browser":
        first, reply, app, url = snapshot(BROWSER_APP, ("Ok",)), "press #1\nkey cmd+s\ndone", BROWSER_APP, PAGE_URL
    elif case == "modal":
        first.dialog, reply = "sheet", "press #1\nkey cmd+s\ndone"
    results = [Result(DONE, "first"), Result(DONE, "second")]
    _, hands, reader, _, _ = run_chain(reply, results, [first], watch=watch, app=app, url=url)

    assert hands.ran and watch.asked == [] and reader.pumps[:2] == [0.01, 0.01]


def test_a_verified_targeted_chain_line_reports_its_busy_control_wait() -> None:
    first = snapshot(labels=("Save", "Delete"))
    busy = snapshot(labels=("Save", "Delete"))
    busy.elements[0].enabled = False
    ready = snapshot(labels=("Save", "Delete"))
    results = [Result(DONE, "press #1", effect=Effect.VERIFIED),
               Result(DONE, "press #2", effect=Effect.VERIFIED)]
    _, hands, reader, _, report = run_chain(
        "press #1\npress #2\ndone", results, [first, busy, ready])

    assert hands.ran == ["press #1", "press #2"] and reader.pumps[0] == pytest.approx(0.25)
    assert report.settle_ms[0] == pytest.approx(0.25)


def test_an_unrelated_quiet_signal_does_not_shorten_a_press_wait() -> None:
    first = snapshot(labels=("Save", "Delete"))
    second = snapshot(labels=("Save", "Delete"))
    results = [Result(DONE, "press #1"), Result(DONE, "press #2")]
    watch = Watch("quiet", sleeps=(0.03,))
    _, hands, reader, _, report = run_chain(
        "press #1\npress #2\ndone", results, [first, second, second, second], watch=watch)

    assert hands.ran == ["press #1", "press #2"]
    assert watch.asked == [(11, 0.08, 0.08, 0.08)]
    assert reader.pumps[:2] == pytest.approx([0.03, 0.05])
    assert report.settle_ms == [pytest.approx(0.08)]


def test_an_unverified_targeted_chain_line_falls_back_when_the_watch_is_silent() -> None:
    first = snapshot(labels=("Save", "Delete"))
    second = snapshot(labels=("Save", "Delete"))
    results = [Result(DONE, "press #1"), Result(DONE, "press #2")]
    watch = Watch("silent")
    _, hands, reader, _, report = run_chain(
        "press #1\npress #2\ndone", results, [first, second, second, second], watch=watch)

    assert hands.ran == ["press #1", "press #2"] and watch.asked
    assert reader.pumps[0] == pytest.approx(0.08)
    assert report.settle_ms == [pytest.approx(0.08)]


@pytest.mark.parametrize("result", [Result(DONE, "press #1", risk="payment"),
                                    Result(DONE, "press #1", fallback="pixel")])
def test_risk_and_fallback_exclude_watch_shortcuts(result: Result) -> None:
    first = snapshot(labels=("Save", "Delete"))
    watch = Watch("quiet", sleeps=(0.03,))
    _, _, reader, _, _ = run_chain("press #1\npress #2\ndone", [result], [first] * 4, watch=watch)

    assert not watch.asked and reader.pumps[0] == pytest.approx(0.08)
