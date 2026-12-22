from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .phrases import Phrase, PhraseIndex


def _index(phrases: Iterable[Phrase]) -> PhraseIndex:
    return PhraseIndex(sorted(phrases, key=len, reverse=True))


@dataclass(frozen=True)
class ModeNames:
    names: PhraseIndex
    switches: PhraseIndex
    openers: PhraseIndex
    closers: PhraseIndex

    @classmethod
    def of(cls, phrases: dict[str, tuple[Phrase, ...]], fillers: tuple[Phrase, ...]) -> ModeNames:
        """Index the names of modes and the words that may stand around them, fillers included."""
        return cls(_index(phrases["names"]), _index(phrases["switches"]),
                   _index((*phrases["openers"], *fillers)), _index((*phrases["closers"], *fillers)))

    def asked_in(self, clause: Phrase, *, is_whole_request: bool) -> slice | None:
        """Where a clause asks for a mode by its name, or None when the same words may forbid something."""
        start = next((index for index in range(len(clause)) if self.names.width_at(clause, index)), None)
        if start is None:
            return None

        end = start + self.names.width_at(clause, start)
        is_closed = end == len(clause) or self.closers.width_at(clause, end) > 0
        is_asked = self._switches_a_mode(clause[:start]) or (is_whole_request and start == 0)

        return slice(start, end) if is_closed and is_asked else None

    def _switches_a_mode(self, before: Phrase) -> bool:
        """Whether these words only turn a mode on or off, with nothing else to do or to leave alone."""
        has_switch = False
        position = 0
        while position < len(before):
            switch = self.switches.width_at(before, position)
            width = switch or self.openers.width_at(before, position)
            if not width:
                return False
            has_switch = has_switch or switch > 0
            position += width

        return has_switch
