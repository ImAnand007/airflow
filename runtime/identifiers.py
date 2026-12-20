from __future__ import annotations

from . import lang

MINIMUM_LETTERS = 2
MAXIMUM_LETTERS = 5
MINIMUM_DIGITS = 3
MAXIMUM_DIGITS = 8


def _prefix(word: str) -> bool:
    return MINIMUM_LETTERS <= len(word) <= MAXIMUM_LETTERS and word.isalpha() and word.isupper()


def _group(word: str, numbers: dict[str, int]) -> str:
    token = word.rstrip(".,!?;")
    if token.isascii() and token.isdigit():
        return token

    number = numbers.get(lang.fold(token))
    return str(number) if number is not None else ""


def _identifier(words: list[str], start: int, numbers: dict[str, int]) -> tuple[str, int] | None:
    parts: list[str] = []
    for word in words[start:]:
        group = _group(word, numbers)
        if not group:
            break
        parts.append(group)
        if len(parts) > MAXIMUM_DIGITS:
            return None

    digits = "".join(parts)
    if not MINIMUM_DIGITS <= len(digits) <= MAXIMUM_DIGITS:
        return None
    if len(parts) > 1 and len({len(part) for part in parts}) != 1:
        return None

    return digits, start + len(parts)


def normalize(words: list[str], code: str, articles: set[str]) -> list[str]:
    """Join spoken numeric groups only after a compact uppercase identifier."""
    if not any(_prefix(word) for word in words):
        return words

    numbers = lang.load(code).fast.get("identifier_numbers", {})
    cleaned: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        match = _identifier(words, index, numbers) if _prefix(word) else None
        if not match:
            cleaned.append(word)
            continue
        if len(cleaned) == 1 and lang.fold(cleaned[0]) in articles:
            cleaned.clear()
        digits, index = match
        cleaned.extend((word, digits))

    return cleaned
