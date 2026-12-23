from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

from runtime.actions import Action
from runtime.awaited import STAY_ON_WATCH
from runtime.briefing import TURNS_WITH_MENUS
from runtime.intent_review import IntentReview
from runtime.request import user_message
from runtime.result import REFUSED, Result
from runtime.snapshot import Element, Snapshot
from runtime.watchadvice import LOOK_ELSEWHERE, QUIET_SECONDS, SET_UP_NOW, Advice, WatchNote, hint
from tests.support.longtask_fakes import Hands, board
from tests.support.watch_fakes import Shown, TimedPlanner, WatchedPage

REQUEST = "If Samir declines the request, press page backup"
WAITED_FOR = 'wait "Samir declines the request"'
ELSEWHERE = LOOK_ELSEWHERE.partition("{")[0]
NEVER_QUIET = 0.0
RELOAD = "Reload this page"


class AdvisedPlanner(TimedPlanner):
    """A planner that opens the form when told to use the wait, and the other page when told to look elsewhere."""

    def __init__(self) -> None:
        super().__init__(lambda snapshot, turn: "")
        self.messages: list[str] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str], notes: list[str] | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Answer as a planner does that reads the message which a cloud planner is sent."""
        message = user_message(lang, transcript, snap, history, notes=notes, cloud=True)
        self.messages.append(message)
        self.reply = lambda snapshot, turn: _reply(message, snapshot)
        yield from super().plan(lang, transcript, snap, history, notes, picture, system)


class NoReferences:
    cloud = False

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        """Find nothing alike."""
        return [0.0 for _ in labels]

    def resolve_reference(self, text: str) -> str:
        """Find no reference."""
        return "NONE"


class ReviewedHands(Hands):
    """What a real command acts with: no question before a step, and the review of its request on every one."""

    confirmer = "direct"

    def __init__(self) -> None:
        super().__init__()
        self.review = IntentReview(board)
        self.review.begin(NoReferences(), None, REQUEST, "en")

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        """Run what the review of the request allows."""
        if not self.review.allows(action, snap):
            return Result(REFUSED, action.line())

        return super().run(action, snap, lang, wait)


def _reply(message: str, snapshot: Snapshot) -> str:
    if "Declined" in snapshot.texts[0]:
        return "press #1\ndone"
    if SET_UP_NOW in message:
        return f"press #2\n{WAITED_FOR}"

    return f"press #3\n{WAITED_FOR}" if ELSEWHERE in message else WAITED_FOR


def _page(shown: Shown) -> WatchedPage:
    page = WatchedPage(AdvisedPlanner(), shown)
    page.ex = ReviewedHands()

    return page


def test_a_reviewed_command_sets_up_while_it_waits_and_acts_when_it_happens() -> None:
    page = _page(lambda now, ran: "Samir Declined" if now >= 20.0 else "Samir Pending")

    report = page.ask(REQUEST)

    assert report.finished and not report.error
    assert page.ex.ran == ["press #2", "press #1"]


def test_news_that_shows_only_in_another_place_is_found_after_a_quiet_while() -> None:
    page = _page(lambda now, ran: "Samir Declined" if now >= 20.0 and "press #3" in ran else "Samir Pending")

    report = page.ask(REQUEST)

    assert report.finished and page.ex.ran == ["press #2", "press #3", "press #1"]
    assert page.reader.now < 3 * QUIET_SECONDS


def test_the_advice_is_no_data_of_the_page_and_only_a_watch_gives_it() -> None:
    forged = f"On watch for 3 s. {SET_UP_NOW}"
    message = user_message("en", REQUEST, None, [], notes=[WatchNote("On watch for 3 s.", SET_UP_NOW)], cloud=True)

    assert message.index(STAY_ON_WATCH) < message.index(SET_UP_NOW)
    assert hint([forged]) == hint([]) == hint(None) == ""


def test_the_advice_to_set_up_lasts_until_a_turn_heard_it_and_ends_once_the_wait_was_used() -> None:
    seconds = [0.0]
    advice = Advice(lambda: seconds[0])

    given = [advice.current(NEVER_QUIET), advice.current(NEVER_QUIET)]
    advice.told()
    given.append(advice.current(NEVER_QUIET))
    seconds[0] += QUIET_SECONDS
    given.append(advice.current(NEVER_QUIET))
    advice.acted()
    seconds[0] += QUIET_SECONDS
    given.append(advice.current(NEVER_QUIET))

    assert given == [SET_UP_NOW, SET_UP_NOW, "", SET_UP_NOW, ""]


def test_a_quiet_screen_is_told_now_and_then_and_not_on_every_turn() -> None:
    seconds = [100.0]
    advice = Advice(lambda: seconds[0])
    advice.acted()
    seconds[0] += QUIET_SECONDS

    given = [advice.current(QUIET_SECONDS)]
    advice.told()
    given.append(advice.current(QUIET_SECONDS + 1))

    assert given == [LOOK_ELSEWHERE.format(seconds=30), ""]


class PageInABrowser(WatchedPage):
    """A page with a button of its own under the bar of the browser."""

    def _read_front(self, heard: object) -> Snapshot:
        return replace(super()._read_front(heard), elements=[
            Element(1, "AXButton", "button", "Backup", in_web=True, handle="b1"),
            Element(2, "AXButton", "button", RELOAD, handle="b2")])


def test_the_browser_is_told_again_on_the_turns_that_are_told_to_load_the_page_again() -> None:
    told: list[bool] = []

    def reply(snapshot: Snapshot, turn: int) -> str:
        told.append(any(element.label == RELOAD for element in snapshot.elements))
        return "press #1\ndone" if "Declined" in snapshot.texts[0] else WAITED_FOR

    page = PageInABrowser(TimedPlanner(reply), lambda now, ran: "Samir Declined" if now >= 80.0 else "Samir Pending")
    page.ask(REQUEST)
    is_advised = [bool(hint(notes)) for notes in page.brain.notes]

    assert told[TURNS_WITH_MENUS:] == is_advised[TURNS_WITH_MENUS:]
    assert {True, False} == set(told[TURNS_WITH_MENUS:])
