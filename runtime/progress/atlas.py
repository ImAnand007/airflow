from __future__ import annotations

from collections import Counter, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..actions import Action
from ..relevance.tokens import command_words
from ..snapshot import Snapshot
from .leads import Lead, Name, find_leads, name_control
from .places import without_figures
from .telling import find_facts
from .unfilled import WRITING_VERBS

ARRIVALS_COMPARED = 6
FEWEST_IDLE_ARRIVALS = 4         # a list worked through one by one shows something new in every other step
MOST_SIGHTS = 12
MOST_PLACES_TOLD = 4
MOST_LEADS = 6
PLACE_CHARACTERS = 50
FIRST_PLACE = "the first screen"
SEEN_BEFORE = (
    "This task keeps opening screens it has already read, and what it looks for is on none of them. The next line must "
    "open one of these, which it has never opened, unless the request is already answered or only waits for something:")
SAID = "Already read"
HERE = "On this screen"
ELSEWHERE = "On other screens"
SECTIONS = "Other sections"


@dataclass
class Sight:
    name: str
    texts: tuple[str, ...]
    latest: Snapshot
    leads: list[Lead] | None = None


class Atlas:
    def __init__(self, request: str) -> None:
        self._request = command_words(request)
        self._sights: dict[int, Sight] = {}
        self._pressed: set[Name] = set()
        self._arrivals: deque[bool] = deque(maxlen=ARRIVALS_COMPARED)
        self._here = 0
        self._is_going_back = False

    def observe(self, place: int, snapshot: Snapshot, name: str) -> None:
        """Keep the latest read of a place, and the texts and the step it was first seen with."""
        self._here = place
        sight = self._sights.get(place)
        if sight is not None:
            sight.latest, sight.leads = snapshot, None
            return

        self._sights[place] = Sight(name or FIRST_PLACE, tuple(snapshot.texts), snapshot)
        if len(self._sights) > MOST_SIGHTS:
            del self._sights[next(iter(self._sights))]

    def arrive(self, *, is_new: bool, is_idle: bool) -> None:
        """Count a read taken after a step: of a place new to the task, or of one that shows what it showed before."""
        self._arrivals.append(is_idle)
        has_come_back = sum(self._arrivals) >= FEWEST_IDLE_ARRIVALS
        self._is_going_back = has_come_back or self._is_going_back and not is_new

    def add(self, action: Action, snapshot: Snapshot | None) -> None:
        """Remember the control a step was done on: a task that writes is filling in, and looks for nothing."""
        if action.verb in WRITING_VERBS:
            self._arrivals.clear()
            self._is_going_back = False

        element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
        if element is not None:
            self._pressed.add(name_control(element))

    def notes(self, *, sees_content: bool) -> list[str]:
        """What the planner has to be told while its steps only bring back places it has seen.

        Args:
            sees_content: Whether the planner may be told texts of the window, and not only names of controls.
        """
        if not self._is_going_back or self._here not in self._sights:
            return []

        read = self._tell_what_was_read() if sees_content else []
        leads = self._tell_leads(sees_content)

        return ["\n".join([*read, SEEN_BEFORE, *leads])] if leads else []

    def find_sections(self) -> list[Lead]:
        """The unopened controls that lead to the other parts of what is open, in the order of the screen."""
        return self._sort_leads()[2][:MOST_LEADS] if self._here in self._sights else []

    def _tell_leads(self, sees_content: bool) -> list[str]:
        """The controls to open next: the ones in front, and only when there are none, those that take a way back."""
        here, elsewhere, sections = self._sort_leads()
        if here:
            return [_tell(HERE, [lead.told(has_id=True, sees_content=sees_content) for lead in here])]
        if not elsewhere:
            return []

        far = [f"{lead.told(has_id=False, sees_content=sees_content)} in {self._name_place(lead)}" for lead in elsewhere]
        told = [_tell(ELSEWHERE, far)]
        if sections:
            told.append(_tell(SECTIONS, [lead.told(has_id=False, sees_content=False) for lead in sections]))

        return told

    def _name_place(self, lead: Lead) -> str:
        """The step that opened the latest place that shows a control."""
        return next(sight.name[:PLACE_CHARACTERS] for sight in reversed(self._sights.values())
                    if any(lead.name == other.name for other in sight.leads or ()))

    def _sort_leads(self) -> tuple[list[Lead], list[Lead], list[Lead]]:
        """The unopened controls worth telling: of this place, of the others, and of the parts of what is open."""
        leads = {place: self._unopened(place) for place in self._sights}
        shown = Counter(name for found in leads.values() for name in {lead.name for lead in found if not lead.is_in_row})
        widest = max(leads.values(), key=len)             # a window over the page hides what leads to its other parts
        sections = {lead.name: lead for lead in widest if shown[lead.name] > 1}

        here = leads.pop(self._here)
        listed = {lead.name for lead in here} | sections.keys()
        others = {lead.name: lead for found in leads.values() for lead in found if lead.name not in listed}
        near = [lead for lead in here if lead.name not in sections and self._is_worth(lead)]
        far = [lead for lead in others.values() if self._is_worth(lead)]

        return near, _by_closeness(far), sorted(sections.values(), key=lambda lead: lead.id)

    def _is_worth(self, lead: Lead) -> bool:
        """Whether a record says something of the request, or is of a kind the task already opened."""
        is_of_an_opened_kind = lead.shape in {without_figures(name) for _, name in self._pressed}

        return lead.is_record and (bool(lead.closeness) or is_of_an_opened_kind)

    def _unopened(self, place: int) -> list[Lead]:
        sight = self._sights[place]
        if sight.leads is None:
            sight.leads = find_leads(sight.latest, self._request)

        return [lead for lead in sight.leads if lead.name not in self._pressed]

    def _tell_what_was_read(self) -> list[str]:
        said: set[str] = set()
        told = []
        for sight in self._sights.values():
            facts = find_facts([text for text in sight.texts if without_figures(text) not in said], self._request)
            said.update(map(without_figures, sight.texts))
            if facts:
                told.append(f"{SAID}, {sight.name[:PLACE_CHARACTERS]}: {', '.join(facts)}")

        return told[-MOST_PLACES_TOLD:]


def _by_closeness(leads: Iterable[Lead]) -> list[Lead]:
    return sorted(leads, key=lambda lead: -lead.closeness)


def _tell(heading: str, leads: Sequence[str]) -> str:
    return f"{heading}: {'; '.join(list(dict.fromkeys(leads))[:MOST_LEADS])}"
