from __future__ import annotations

from collections.abc import Callable

from runtime import watchadvice
from runtime.actions import Action
from runtime.longtask import Budget
from runtime.onwatch import LOOKS_AT_FLICKERS, Watch
from runtime.progress.tracker import Progress
from runtime.session_types import Report
from runtime.sightings import Sightings
from runtime.snapshot import Snapshot
from runtime.watchadvice import QUIET_SECONDS
from tests.support.watch_fakes import LIMITS

APP = {"name": "Board", "pid": 3}
AWAITED = Action("wait", text="Ana declines")


def _shows(*texts: str) -> Snapshot:
    return Snapshot(app=APP, window="Board", texts=list(texts))


def _watch_that_told_its_first_turn(clock: Callable[[], float] = lambda: 0.0) -> Watch:
    progress = Progress(Report(lang="en", transcript="if Ana declines, call Luis"), [], None)
    watch = Watch(Budget(3, 3, limits=dict(LIMITS), clock=clock), progress)
    watch.waits(AWAITED, _shows("Pending"), has_acted=False)
    watch.notes()
    watch.round_goes_on(ran_an_action=False, has_only_told=False)

    return watch


def test_only_words_that_come_or_go_are_news() -> None:
    sightings = Sightings(lambda: 0.0)
    sightings.begin()
    for texts, news_count in ((["12:00:01", "Pending"], 0), (["12:00:02", "Pending"], 0),
                           (["12:00:03", "Pending", "Ana declined"], 1), (["12:00:04", "Pending", "Ana declined"], 1)):
        sightings.see("turn", _shows(*texts))

        assert sightings.news_count == news_count


def test_news_that_a_round_only_looked_at_is_still_news_on_the_next_turn_of_the_planner() -> None:
    watch = _watch_that_told_its_first_turn()
    assert watchadvice.is_quiet(watch.notes())

    watch.saw(_shows("Pending", "Ana declined"))
    looks = [watchadvice.is_quiet(watch.notes()) for _ in range(2)]
    watch.round_goes_on(ran_an_action=False, has_only_told=False)

    assert looks == [False, False]
    assert watchadvice.is_quiet(watch.notes())


def test_what_shows_after_the_step_that_a_reply_ran_before_its_wait_is_news() -> None:
    watch = _watch_that_told_its_first_turn()

    watch.waits(AWAITED, _shows("Cue ready"), has_acted=True)
    watch.saw(_shows("Cue ready", "Ana declined"))
    notes = watch.notes()

    assert 'appeared: "Ana declined"' in notes[0] and "Cue ready" not in notes[0]
    assert not watchadvice.is_quiet(notes)


def test_the_turn_after_a_step_may_bring_what_came_while_it_ran() -> None:
    watch = _watch_that_told_its_first_turn()

    watch.waits(AWAITED, _shows("Cue ready", "Ana declined"), has_acted=True)
    quiet_turns = []
    for _ in range(2):
        quiet_turns.append(watchadvice.is_quiet(watch.notes()))
        watch.round_goes_on(ran_an_action=False, has_only_told=False)

    assert quiet_turns == [False, True]


def test_a_turn_that_has_to_say_whether_the_task_is_over_is_not_a_quiet_one() -> None:
    watch = _watch_that_told_its_first_turn()
    watch.progress.report.tell("Ana declined and Luis was called.")

    assert watch.round_goes_on(ran_an_action=False, has_only_told=True)
    assert not watchadvice.is_quiet(watch.notes())

    watch.waits(AWAITED, _shows("Pending"), has_acted=False)
    assert watchadvice.is_quiet(watch.notes())


def _quiet_turns(watch: Watch, screens: list[Snapshot]) -> list[bool]:
    turns = []
    for screen in screens:
        watch.saw(screen)
        turns.append(watchadvice.is_quiet(watch.notes()))
        watch.round_goes_on(ran_an_action=False, has_only_told=False)

    return turns


def test_texts_that_only_flicker_are_decided_on_a_few_times_and_then_only_watched() -> None:
    watch = _watch_that_told_its_first_turn()
    whole, partial = _shows("Pending", "Taxiing"), _shows("Pending")

    turns = _quiet_turns(watch, [whole, partial, *[whole, partial] * 6])

    assert turns[1] is False
    assert turns.count(False) <= 1 + LOOKS_AT_FLICKERS
    assert all(turns[-4:])


def test_a_new_text_among_texts_that_flicker_is_decided_on_at_once() -> None:
    watch = _watch_that_told_its_first_turn()
    _quiet_turns(watch, [_shows("Pending", "Taxiing"), _shows("Pending")] * 8)

    turns = _quiet_turns(watch, [_shows("Pending", "Taxiing", "Ana declined"), _shows("Pending", "Ana declined")])

    assert turns == [False, False]


def test_texts_that_go_on_flickering_are_decided_on_again_after_a_while() -> None:
    seconds = [0.0]
    watch = _watch_that_told_its_first_turn(lambda: seconds[0])
    flickers = [_shows("Pending", "Taxiing"), _shows("Pending")]
    assert _quiet_turns(watch, flickers * 8)[-2:] == [True, True]

    seconds[0] = QUIET_SECONDS + 1

    assert _quiet_turns(watch, flickers)[0] is False


def test_news_told_on_a_turn_that_does_not_wait_is_not_told_again_as_news_on_the_next() -> None:
    watch = _watch_that_told_its_first_turn()
    watch.round_goes_on(ran_an_action=True, has_only_told=False)
    watch.saw(_shows("Pending", "Ana declined"))
    watch.notes()
    watch.round_goes_on(ran_an_action=False, has_only_told=False)

    watch.waits(AWAITED, _shows("Pending", "Ana declined"), has_acted=False)

    assert watchadvice.is_quiet(watch.notes())
