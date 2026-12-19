from __future__ import annotations

_OPEN_TO_CLOSE: dict[str, str] = {
    '"': '"',
    "“": "”",
    "«": "»",
    "‘": "’",
    "`": "`",
    "'": "'",
}


def _is_inner_apostrophe(text: str, index: int) -> bool:
    """Whether a straight quote is an apostrophe inside a word."""
    if index == 0 or index + 1 >= len(text):
        return False

    return text[index - 1].isalnum() and text[index + 1].isalnum()


def _opens_quotation(text: str, index: int) -> bool:
    """Whether a quotation starts at this character."""
    character = text[index]
    if character not in _OPEN_TO_CLOSE:
        return False
    if character != "'":
        return True

    before = index == 0 or not text[index - 1].isalnum()
    after = index + 1 < len(text) and not text[index + 1].isspace()

    return before and after


def _closes_quotation(text: str, index: int, closer: str) -> bool:
    """Whether the closing character ends a quotation here."""
    if text[index] != closer:
        return False

    return not (closer == "'" and _is_inner_apostrophe(text, index))


def find_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Return the character spans of quoted text, quotation marks included.

    An unclosed quotation runs to the end of the text so nothing inside it can act as a command.
    """
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(text):
        if not _opens_quotation(text, index):
            index += 1
            continue
        closer = _OPEN_TO_CLOSE[text[index]]
        end = next((at for at in range(index + 1, len(text)) if _closes_quotation(text, at, closer)), None)
        if end is None:
            found.append((index, len(text)))
            break
        found.append((index, end + 1))
        index = end + 1

    return tuple(found)


def is_inside(ranges: tuple[tuple[int, int], ...], start: int, end: int) -> bool:
    """Whether the character range lies inside any of the quoted spans."""
    return any(begin < end and start < finish for begin, finish in ranges)


def has_quotation(text: str) -> bool:
    """Whether the text contains quoted content."""
    return bool(find_spans(text))
