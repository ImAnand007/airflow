from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise

import pytest

from runtime.onwatch import NOT_YET
from runtime.otherside import SLICE_SECONDS
from runtime.realtime.task import run_as_task
from runtime.sightings import LEAD
from runtime.snapshot import Snapshot
from runtime.taskends import IDLE
from tests.support.watch_fakes import LIMITS, TURN_SECONDS, TimedPlanner, WatchedPage

REQUEST = "If Samir declines the request, press page backup"
WAITED_FOR = 'wait "Samir declines the request"'
DECLINES_AT = 100.0
STILL_PENDING = 'answer "Samir is still pending, so nothing was paged."'
PAGED = "Samir declined and the backup was paged."


def _responders(now: float, ran: list[str]) -> str:
    if ran:
        return "Samir Declined, backup paged"

    return "Samir Declined" if now >= DECLINES_AT else "Samir Pending"


def _page(*not_yet: str) -> WatchedPage:
    """A page where the planner says each of `not_yet` in turn until the event, then acts and tells that it did."""
    def reply(snapshot: Snapshot, turn: int) -> str:
        if "paged" in snapshot.texts[0]:
            return f'answer "{PAGED}"\ndone'

        return "press #1" if "Declined" in snapshot.texts[0] else not_yet[turn % len(not_yet)]

    return WatchedPage(TimedPlanner(reply), _responders)


def _is_reminded(page: WatchedPage) -> bool:
    return any(NOT_YET in turn["history"] for turn in page.brain.turns)


@pytest.mark.parametrize("not_yet", [
    (WAITED_FOR,),
    (WAITED_FOR, "wait"),
    (WAITED_FOR, "done"),
    (WAITED_FOR, STILL_PENDING),
    (WAITED_FOR, f"{STILL_PENDING}\ndone"),
    (WAITED_FOR, "look"),
])
def test_what_the_planner_waits_for_is_acted_on_when_it_happens(not_yet: tuple[str, ...]) -> None:
    page = _page(*not_yet)

    report = page.ask(REQUEST)

    assert page.ex.ran == ["press #1"] and page.reader.now >= DECLINES_AT
    assert report.finished and not report.error and report.answer == PAGED


def test_a_change_of_words_reaches_the_planner_at_once() -> None:
    page = _page(WAITED_FOR)

    page.ask(REQUEST)

    asked_after_it_happened = min(moment for moment in page.brain.asked_at if moment >= DECLINES_AT)
    assert asked_after_it_happened - DECLINES_AT <= 2 * SLICE_SECONDS


def test_the_planner_is_asked_only_now_and_then_while_nothing_changes() -> None:
    page = _page(WAITED_FOR)

    page.ask(REQUEST)

    assert len(page.brain.asked_at) <= DECLINES_AT / LIMITS["wait_ceiling_s"] + 3


@pytest.mark.parametrize(("request_text", "most_seconds"), [
    ("When Samir declines, page the backup", 16.0), ("Page the backup at 14:30 if Samir declines", 5.0),
])
def test_a_request_with_an_hour_in_it_is_looked_at_more_often(request_text: str, most_seconds: float) -> None:
    page = _page(WAITED_FOR)

    page.ask(request_text)

    waits = [later - earlier - TURN_SECONDS for earlier, later in pairwise(page.brain.asked_at[:4])]
    assert waits == pytest.approx([most_seconds] * 3, abs=2 * SLICE_SECONDS)


def test_what_can_be_set_up_first_is_done_and_the_same_reply_goes_on_watch() -> None:
    replies = {0: f"press #2\n{WAITED_FOR}"}
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: replies.get(turn, WAITED_FOR if page.reader.now < DECLINES_AT
                                                                       else "done")),
                       lambda now, ran: "Samir Declined" if now >= DECLINES_AT else "Samir Pending")

    report = page.ask(REQUEST)

    assert page.ex.ran == ["press #2"] and page.reader.now >= DECLINES_AT
    assert report.finished and page.brain.asked_at[1] > LIMITS["wait_ceiling_s"]


@pytest.mark.parametrize("reply", ["done", 'answer "Nobody has replied."\ndone'])
def test_a_done_with_no_wait_declared_before_it_ends_at_once(reply: str) -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: 'press #1' if turn == 0 else reply), _responders)

    report = page.ask("see if anyone replied to my email")

    assert report.finished and len(page.brain.asked_at) == 2
    assert not _is_reminded(page)


def test_an_answer_ends_a_question_that_holds_a_condition_with_no_wait() -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: 'answer "Nadie respondió."\ndone'), _responders)
    page.seeing = True

    report = page.ask("decime si alguien respondió el correo", "es")

    assert report.finished and report.answer == "Nadie respondió."
    assert len(page.brain.asked_at) == 1 and page.reader.now == TURN_SECONDS


@pytest.mark.parametrize("reply", ['answer "He withdrew it."\ndone', 'answer "He withdrew it."'])
def test_the_planner_ends_its_own_watch_after_one_reminder(reply: str) -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: reply if turn else WAITED_FOR),
                       lambda now, ran: "Request withdrawn" if now > 5 else "Samir Pending", probability_done=0.0)
    page.seeing = True

    report = page.ask(REQUEST)

    assert report.finished and not report.error and report.answer == "He withdrew it."
    assert len(page.brain.asked_at) == 3
    assert page.brain.turns[-1]["history"].count(NOT_YET) == 1


def test_a_done_after_an_action_on_watch_gets_no_reminder() -> None:
    page = _page(WAITED_FOR)

    page.ask(REQUEST)

    assert not _is_reminded(page)


def test_an_answer_from_before_the_action_is_not_told_at_the_end() -> None:
    replies = [WAITED_FOR, STILL_PENDING, "press #1", "done"]
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: replies[turn] if turn < len(replies) else "done"), _responders)
    page.seeing = True

    report = page.ask(REQUEST)

    assert page.ex.ran == ["press #1"] and _is_reminded(page)
    assert report.finished and "pending" not in report.answer


def test_an_answer_told_before_a_wait_is_not_told_at_the_end() -> None:
    page = _page(f"{STILL_PENDING}\n{WAITED_FOR}")
    page.seeing = True
    page.brain.reply = _without_its_answer(page.brain.reply)

    report = page.ask(REQUEST)

    assert report.finished and "pending" not in report.answer


def _without_its_answer(reply: Callable[[Snapshot, int], str]) -> Callable[[Snapshot, int], str]:
    return lambda snapshot, turn: "done" if "paged" in snapshot.texts[0] else reply(snapshot, turn)


def test_waits_from_before_the_watch_do_not_end_it() -> None:
    page = _page(*["wait"] * int(LIMITS["wait_budget_s"]), *[WAITED_FOR] * 20)

    report = page.ask(REQUEST)

    assert report.finished and page.ex.ran == ["press #1"]


def test_what_the_task_itself_opened_is_not_told_as_news() -> None:
    replies = {1: "press #2"}
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: replies.get(turn, WAITED_FOR)),
                       lambda now, ran: "Samir Pending | Details of the request" if ran else "Samir Pending")

    page.ask(REQUEST)

    assert page.ex.ran == ["press #2"]
    assert not any("Details" in note for notes in page.brain.notes for note in notes)


def test_what_is_waited_for_is_written_once_in_the_history() -> None:
    page = _page(WAITED_FOR)

    page.ask(REQUEST)

    assert page.brain.turns[-1]["history"].count(WAITED_FOR) == 1


@pytest.mark.parametrize("flashes_at", [10.0, 20.0])
def test_a_message_that_flashes_by_between_two_turns_is_told_to_the_planner(flashes_at: float) -> None:
    page = WatchedPage(TimedPlanner(lambda snapshot, turn: WAITED_FOR),
                       lambda now, ran: "Samir Pending | Samir declined" if flashes_at <= now < flashes_at + 0.4 else "Samir Pending")

    page.ask(REQUEST)

    told = [note for notes in page.brain.notes for note in notes if note.startswith(LEAD.partition("{")[0])]
    first_turn_after_it = next(turn for turn, moment in enumerate(page.brain.asked_at) if moment >= flashes_at)
    assert ' s appeared: "Samir declined"' in "\n".join(page.brain.notes[first_turn_after_it])
    assert any(' s appeared: "Samir declined"' in note and ' s went: "Samir declined"' in note for note in told)


def test_a_planner_that_sees_only_controls_is_not_told_what_the_screen_said() -> None:
    page = _page(WAITED_FOR)
    page.brain.sees_content = False

    page.ask(REQUEST)

    assert not any("Samir" in note for notes in page.brain.notes for note in notes)


def test_rounds_with_nothing_but_an_answer_still_end_a_task_that_declared_no_wait() -> None:
    page = _page(STILL_PENDING)

    report = page.ask("page the backup")

    assert report.error == IDLE.format(n=3) and page.ex.ran == []


def test_a_task_delegated_by_a_live_conversation_stays_on_watch() -> None:
    page = _page(WAITED_FOR)

    outcome = run_as_task(page, REQUEST, "en")

    assert outcome.state.value == "done" and page.ex.ran == ["press #1"]


def test_a_text_the_request_waits_for_does_not_finish_the_task_when_it_shows() -> None:
    page = _page('wait "the page says Declined"')

    report = page.ask('Wait until the page says "Declined", then press page backup')

    assert page.ex.ran == ["press #1"] and report.finished
