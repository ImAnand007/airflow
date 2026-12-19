from __future__ import annotations

from collections.abc import Sequence

TokenSurfaces = Sequence[tuple[str, bool]]


class TokenIndex:
    def __init__(self, surfaces: TokenSurfaces) -> None:
        self.surfaces = tuple(surfaces)
        self._children: list[dict[str, int]] = [{}]
        self._tokens: list[list[int]] = [[]]
        for token, (text, _starts_word) in enumerate(surfaces):
            self._insert(token, text.strip())

    def _insert(self, token: int, spelling: str) -> None:
        if not spelling:
            return

        node = 0
        for character in spelling:
            node = self._ensure_child(node, character)

        self._tokens[node].append(token)

    def _ensure_child(self, node: int, character: str) -> int:
        child = self._children[node].get(character)
        if child is not None:
            return child

        child = len(self._children)
        self._children[node][character] = child
        self._children.append({})
        self._tokens.append([])

        return child

    def interesting(self, haystack: str) -> list[int]:
        """Token ids whose stripped surface occurs in the folded labels."""
        matched: set[int] = set()
        for start in range(len(haystack)):
            matched.update(self._collect(haystack, start))

        return sorted(matched)

    def _collect(self, haystack: str, start: int) -> list[int]:
        node = 0
        found: list[int] = []
        for position in range(start, len(haystack)):
            child = self._children[node].get(haystack[position])
            if child is None:
                break

            node = child
            if self._tokens[node]:
                found.extend(self._tokens[node])

        return found
