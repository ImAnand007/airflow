from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from .actions import Action
from .appnotes import select
from .briefing import Briefing
from .draft import key
from .recall.delivery import RecallDelivery, RecallTurn
from .session_policy import load_app_notes
from .world import foresight, layers, store
from .world.schema import World

if TYPE_CHECKING:
    from .plandispatch import Planner
    from .pictureencoding import Picture
    from .session_types import FrontContext
    from .snapshot import Snapshot


class Teller(Protocol):
    def _front_context(self) -> FrontContext: ...

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str: ...


@dataclass(frozen=True)
class Words:
    text: str
    language: str


@dataclass(frozen=True)
class Request:
    words: Words
    snapshot: Snapshot
    notes: tuple[str, ...]
    picture: str
    history: tuple[str, ...] = ()

    def is_the_same_as(self, other: Request) -> bool:
        """Whether two requests tell a planner the same: the same words, screen, notes, picture and earlier steps."""
        return (key(self.words.text) == key(other.words.text) and self.words.language == other.words.language
                and self.notes == other.notes and self.history == other.history and self.picture == other.picture
                and _is_same_read(self.snapshot, other.snapshot))

    def sent_to(self, planner: Planner) -> Iterator[Action]:
        """Ask a planner this request."""
        return planner.plan(self.words.language, self.words.text, self.snapshot, list(self.history), list(self.notes),
                            picture=self.picture)


def request_for(words: Words, snapshot: Snapshot, picture: Picture, teller: Teller) -> Request | None:
    """The request the first turn of a cloud task sends, or None when the task begins with no planner turn."""
    bundle = str((snapshot.app or {}).get("bundle_id") or "")
    known = _known_world()
    if known is not None and foresight.is_carried_out_here(known, words.text, words.language, bundle):
        return None

    skills = foresight.skills_to_offer(known, words.text, words.language, bundle) if known is not None else ()
    learned = foresight.notes_of(known, skills, words.text, bundle) if known is not None else []
    where = teller._where(snapshot, True, teller._front_context())

    notes = [where] if where else []
    notes += select.for_app(load_app_notes(), snapshot) + learned + _recalled(words, bundle) + [picture.note()]

    return Request(words, Briefing(words.text).screen(snapshot, [], notes), tuple(notes), picture.data_url)


def _known_world() -> World | None:
    try:
        world = layers.load() if store.is_enabled() else World()
    except (OSError, ValueError):        # a file that is not safe to read is no reason to fail the draft
        return None

    return world if world != World() else None


def _recalled(words: Words, bundle: str) -> list[str]:
    turn = RecallTurn(bundle_id=bundle, is_guided=False, is_dry_run=False, sees_content=True, is_cloud=True,
                      is_draft=False, accepts_notes=True)

    return RecallDelivery(words.text, words.language).notes(turn)


def _is_same_read(asked: Snapshot, wanted: Snapshot) -> bool:
    if asked is wanted:
        return True

    return (len(asked.elements) == len(wanted.elements) and asked.texts == wanted.texts
            and all(one is other for one, other in zip(asked.elements, wanted.elements, strict=True)))
