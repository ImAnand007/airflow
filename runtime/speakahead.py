from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol

from . import browserread, look, ocrprivacy, plandispatch
from .aheadplanner import AheadPlanner, AskedAhead
from .draft import key
from .fast import BRAIN, Step, config
from .firstturn import Request, Words, request_for
from .intelligence.pricing import charge
from .live_types import LiveReport
from .picturebudget import still_matches, take_context
from .recall.references import has_marker
from .revision import DRAFT_CLAUSE, Revision, Ticket

if TYPE_CHECKING:
    from .draft import Drafter
    from .executor import Executor
    from .look import PictureRequest
    from .session import Session
    from .sightclaim import Ahead, SightClaim
    from .snapshot import Snapshot

MOST_CALLS = 2                          # a sentence never pays for more
PICTURE_WAIT_IN_SECONDS = 0.5


class Host(Protocol):
    cloud: Session | None
    log: Callable[[str], None]
    ex: Executor
    session: Session
    drafter: Drafter
    revision: Revision
    pre_snap: Snapshot | None
    picture_request: PictureRequest
    draft_used: bool
    draft_ticket: Ticket | None
    _sight: SightClaim

    def _is_pre_read_current(self) -> bool: ...

    def _tell_looked(self, app: str, is_surface: bool) -> None: ...

    def _spare_connection(self) -> None: ...


class SpeakAhead:
    def __init__(self, host: Host) -> None:
        """Ask the planner for the first turn of a request while the person is still saying it."""
        self._host = host
        self._asked: list[AskedAhead] = []

    @staticmethod
    def is_on() -> bool:
        """Whether the saved configuration asks for it (data/fast.yaml: draft.first_turn)."""
        settings = config()

        return bool((settings.get("draft") or {}).get("first_turn")) and not settings.get("planner_conversation")

    def consider(self, words: Words, steps: list[Step], quiet_in_milliseconds: float, is_task: bool) -> None:
        """Ask for the first turn once the speaker went quiet, when the words go to the planner."""
        if not self._has_settled(quiet_in_milliseconds) or not (is_task or _is_left_to_a_model(steps)):
            return
        if has_marker(words.text) or not self._can_ask():
            return

        host = self._host
        snapshot, ahead, ticket = host.pre_snap, host._sight.ahead, host.revision.ticket(DRAFT_CLAUSE)
        asked = AskedAhead(host.cloud.brain, lambda: self._request(words, snapshot, ahead, ticket))
        host.drafter.max_calls = MOST_CALLS
        if not host.drafter.ask(words.text, words.language, snapshot, asked.lines, owner=asked):
            return

        self._asked.append(asked)
        host.draft_ticket = ticket
        host._spare_connection()

    def has_answer(self, text: str) -> bool:
        """Whether the first turn of these words was asked and the screen it was asked on still stands."""
        draft, ticket = self._host.drafter.current, self._host.draft_ticket
        if draft is None or not isinstance(draft.owner, AskedAhead) or draft.text_key != key(text):
            return False

        return ticket is not None and self._host.revision.is_current(ticket) and self._host._is_pre_read_current()

    @contextmanager
    def answering(self, text: str) -> Iterator[None]:
        """Let the cloud session take the answer that was asked ahead for the request it is about to run."""
        session, draft = self._host.cloud, self._host.drafter.take(text) if self.has_answer(text) else None
        if draft is None:
            yield
            return

        session.asked_ahead = AheadPlanner(session.brain, draft, draft.owner)
        try:
            yield
        finally:
            session.asked_ahead = None
            self._host.draft_used = draft.owner.is_used

    def forget(self) -> None:
        """Leave out of the next command what was asked for one that ended with no report, and log what it cost."""
        spent = LiveReport()
        self.count(spent)
        if spent.cloud_calls:
            self._host.log(f"  ahead    {spent.cloud_calls} asked for nothing, ${spent.cost_usd:.5f}")

    def count(self, report: LiveReport) -> None:
        """Add to a report what was spent on questions whose answer was not used."""
        asked, self._asked = self._asked, []
        for wasted in (question for question in asked if question.is_wasted):
            report.cloud_calls += 1
            report.cost_usd = round(report.cost_usd + (charge(wasted.planner.last) or 0.0), 6)

    def _has_settled(self, quiet_in_milliseconds: float) -> bool:
        settings = config().get("draft") or {}
        name = "first_turn_quiet_ms" if self._host.drafter.calls == 0 else "second_turn_quiet_ms"

        return quiet_in_milliseconds >= float(settings[name])

    def _can_ask(self) -> bool:
        host = self._host
        brain = getattr(host.cloud, "brain", None)
        if host._sight.ahead is None or host._sight.is_claimed or getattr(host.ex, "active", False):
            return False
        if not all(plandispatch.accepts_parameter(brain, name) for name in ("notes", "picture")):
            return False

        return look.always() and host._is_pre_read_current()

    def _request(self, words: Words, snapshot: Snapshot, ahead: Ahead, ticket: Ticket) -> Request | None:
        """The request, once its picture is taken and only while nothing on the screen or in the words changed."""
        try:
            picture = ahead[0].result(timeout=PICTURE_WAIT_IN_SECONDS)
        except TimeoutError:
            return None
        if picture is None:
            return None

        request = request_for(words, snapshot, picture, self._host.cloud)
        if request is None or not self._may_send(snapshot, ahead, ticket):
            return None

        self._host._tell_looked((snapshot.app or {}).get("name") or "", look.is_of_a_surface(snapshot, picture))

        return request

    def _may_send(self, snapshot: Snapshot, ahead: Ahead, ticket: Ticket) -> bool:
        host, (watch, mark) = self._host, ahead[1]
        screen = host.picture_request.screen
        if host.ex.stop.is_set() or not host.revision.is_current(ticket) or watch.changed_since(mark):
            return False
        if not screen.is_enabled() or ocrprivacy.has_sensitive_snapshot(snapshot):
            return False
        if not browserread.snapshot_browser_matches(snapshot, host.session.reader) or not host._is_pre_read_current():
            return False

        return still_matches(screen.read(), take_context(snapshot))


def _is_left_to_a_model(steps: list[Step]) -> bool:
    return len(steps) == 1 and steps[0].status == BRAIN and steps[0].intent == "none" and steps[0].control is None
