from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from .. import lang
from ..items.limits import SEPARATOR
from ..items.names import shared_name, without_identifier
from ..quoting import quote_field
from ..relevance.tokens import is_said, words
from ..snapshot import Element, Snapshot
from .places import without_figures

LEADING_KINDS = frozenset({"button", "icon", "link", "row", "tab"})
ROW_KIND, CELL_KIND, LINK_KIND = "row", "cell", "link"
ADDITION = " — "                 # after it a page tells a repeated name apart, often with ages and counts that move
NAME_CHARACTERS = 50
CONTEXT_CHARACTERS = 60
FEWEST_LETTERS = 3
Name = tuple[str, str]


@dataclass(frozen=True)
class Lead:
    id: int
    name: Name
    label: str
    context: tuple[str, ...]     # what its row says: the texts the request names, or else the last of them
    is_in_row: bool
    closeness: float             # how much the request says of it, and of few other controls

    @property
    def is_record(self) -> bool:
        """Whether it opens one thing among others: a button of its own is a command of its screen."""
        return self.is_in_row or self.name[0] == LINK_KIND

    @property
    def shape(self) -> str:
        """The name without its figures: another control with the same one is of the same kind of record."""
        return without_figures(self.name[1])

    def told(self, *, has_id: bool, sees_content: bool) -> str:
        """How the planner is told of the control: with its number only on the screen in front."""
        number = f"#{self.id} " if has_id else ""
        context = quote_field(", ".join(self.context), CONTEXT_CHARACTERS) if sees_content else ""

        return f'{number}{self.name[0]} "{quote_field(self.label, NAME_CHARACTERS)}"{f" ({context})" if context else ""}'


def name_control(element: Element) -> Name:
    """The kind and the name of a control, the same one while the figures its page adds to the name move."""
    name, dash, addition = without_identifier(element.label).partition(ADDITION)

    return element.kind, f"{name}{dash}{without_figures(addition)}"


def find_leads(snapshot: Snapshot, request: tuple[str, ...]) -> list[Lead]:
    """The controls of a window that may lead somewhere without a risk, the closest to the request first.

    Args:
        snapshot: The read.
        request: The words of the request that say something.
    """
    is_page = any(element.in_web for element in snapshot.elements)
    rows = [element for element in snapshot.elements if element.kind == ROW_KIND and element.frame]
    cells = [element for element in snapshot.elements if element.kind == CELL_KIND and element.frame]
    headings = {row.id for row in rows if _is_heading(row, cells, snapshot.elements)}
    found: list[tuple[Element, list[str]]] = []
    begun: set[int] = set()
    for element in snapshot.elements:
        if not _may_lead(element) or is_page and not element.in_web:
            continue

        row = next((row for row in rows if element.frame and _is_beside(element, row)), None)
        if row is None:
            found.append((element, []))
        elif row.id not in headings and element is not row and (row.id not in begun or _named(shared_name(element.label), request)):
            begun.add(row.id)
            texts = _texts_of([cell for cell in cells if _is_beside(cell, row)])
            found.append((element, [text for text in texts if text != shared_name(element.label)]))

    return _rank(found, request)


def _rank(found: Sequence[tuple[Element, list[str]]], request: tuple[str, ...]) -> list[Lead]:
    named = [_named(" ".join((shared_name(element.label), *texts)), request) for element, texts in found]
    common = Counter(word for spoken in named for word in spoken)
    leads = [Lead(element.id, name_control(element), shared_name(element.label), _context(texts, request),
                  bool(texts),
                  sum(1 / common[word] for word in spoken))
             for (element, texts), spoken in zip(found, named)]

    return sorted(leads, key=lambda lead: (not lead.is_record, -lead.closeness))


def _is_heading(row: Element, cells: Sequence[Element], elements: Sequence[Element]) -> bool:
    """Whether every cell of a row that says something is only a control, as the names of the columns are."""
    controls = {shared_name(element.label) for element in elements
                if element.kind not in (ROW_KIND, CELL_KIND) and element.frame and _is_beside(element, row)}
    said = {text for cell in cells if _is_beside(cell, row) for text in _texts_of([cell])}

    return bool(said) and said <= controls


def _texts_of(cells: Sequence[Element]) -> list[str]:
    parts = [shared_name(part) for cell in cells for part in without_identifier(cell.label).split(SEPARATOR)]
    said = [part for part in parts if sum(map(str.isalpha, part)) >= FEWEST_LETTERS]

    return list(dict.fromkeys(said))


def _context(texts: Sequence[str], request: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(text for text in texts if _named(text, request)) or tuple(texts[-1:])


def _named(text: str, request: tuple[str, ...]) -> set[str]:
    return {word for word in words(text) if is_said(word, request)}


def _may_lead(element: Element) -> bool:
    is_reachable = element.enabled and not element.seen and element.kind in LEADING_KINDS

    return is_reachable and any(map(str.isalnum, element.label)) and not _has_risk(element.label)


def _has_risk(label: str) -> bool:
    said = words(label)

    return any(word in lang.risk_words(code) for code in lang.available() for word in said)


def _is_beside(element: Element, row: Element) -> bool:
    middle = element.frame[1] + element.frame[3] / 2

    return row.frame[1] <= middle <= row.frame[1] + row.frame[3]
