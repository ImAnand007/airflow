import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache

from .answerlanguage import matches, phrases, settings
from .snapshot import Snapshot
from .lang import fold

_COMPANY = re.compile(r"[\w][\w &'’+.,-]{0,79}")
_PERIOD = re.compile(r"\b(?:19|20)\d{2}\b")
_VISIBLE = {"text", "statictext", "row", "cell", "link", "heading", "group", "button"}


@dataclass(frozen=True)
class Profile:
    context: str
    employer: re.Pattern[str]
    role: re.Pattern[str]
    employment: str
    current: str
    former: str


@cache
def _patterns() -> Profile:
    languages = tuple(settings()[1].values())
    labels = "|".join(pack.employer for pack in languages)
    roles = "|".join(pack.position for pack in languages)

    return Profile(
        "|".join(pack.profile for pack in languages),
        re.compile(rf"^(?:{labels})\s*:?\s+"),
        re.compile(rf"^(?:[\w&-]+\s+){{0,4}}(?:{roles})\s+"),
        "|".join(pack.employment for pack in languages),
        "|".join(pack.present for pack in languages),
        "|".join(pack.former for pack in languages),
    )


def asks_workplace(question: str, language: str) -> bool:
    """Recognize only a whole question about the speaker's current employer."""
    normalized = " ".join(re.findall(r"\w+", fold(question)))

    return bool(re.fullmatch(phrases(language).workplace, normalized))


def _employers(rows: list[str], window: str) -> Iterator[str]:
    patterns = _patterns()
    lines = [line.strip() for row in rows for line in row.splitlines() if line.strip()]
    profile = any(matches(patterns.context, line) for line in (window, *lines))
    for index, row in enumerate(lines):
        heading, _, detail = row.partition("·")
        heading = heading.split("|")[0].strip()
        if matches(patterns.former, row):
            continue

        following = lines[index + 1] if index + 1 < len(lines) else ""
        period = detail if _PERIOD.search(detail) else following
        dated = bool(_PERIOD.search(period))
        if dated and not matches(patterns.current, period):
            continue

        match = patterns.employer.match(fold(heading))
        if not match and profile:
            match = patterns.role.match(fold(heading))

        if match:
            yield " ".join(heading.split()[len(match.group().split()):])
        elif dated and matches(patterns.employment, detail):
            yield heading


def workplace_reply(snapshot: Snapshot, reads: list[str], language: str) -> str:
    """Return a single supported employer without treating editable fields as evidence."""
    labels = [element.label for element in snapshot.elements if element.kind in _VISIBLE
              and not element.offscreen and not element.secure and element.region not in {"navigation", "banner"}]
    sources = (labels, snapshot.texts, reads)
    names = {fold(name): name for rows in sources for name in _employers(rows, snapshot.window)
             if _COMPANY.fullmatch(name)}
    if len(names) != 1:
        return ""

    company = next(iter(names.values())).rstrip(".")

    return phrases(language).workplace_reply.format(company=company)
