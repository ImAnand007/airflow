from dataclasses import dataclass


@dataclass(frozen=True)
class PageRead:
    source: str
    text: str
    note: str


def from_contract(note: str, rows: list[str]) -> PageRead | None:
    """Build a page read from a successful sessionfront read, or None when it failed."""
    if not rows:
        return None

    source = rows[0]
    text = rows[1] if len(rows) > 1 else ""

    return PageRead(source=source, text=text, note=note)
