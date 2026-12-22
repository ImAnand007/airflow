from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache

from .. import lang
from ..snapshot import Snapshot, quote_field
from .effectmark import Ran

SAID = "Then the window said: "
MOST_NEW_TEXTS = 3         # with more of them at once the whole view is another one, and only a refusal stands out
FEWEST_WORDS = 3
MOST_MESSAGES = 2
MOST_CHARACTERS = 160
SHOWN_CHARACTERS = 60      # enough to know a message again where another place cut it
NOT_LETTERS = re.compile(r"[\W\d_]+")
QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
REFUSED = (
    "The window answered your step with a refusal, quoted under it. Before anything else, change what it was refused for: "
    "another of the ways or choices it leaves, never the same one again.")


class Answers:
    def __init__(self) -> None:
        """Compare each read with the one before it: a window often answers a step some reads later."""
        self._shown: frozenset[str] | None = None

    def read(self, history: list[str], ran: Ran, after: Snapshot) -> None:
        """Quote in the history the messages that this read shows and the one before it did not."""
        before, self._shown = self._shown, frozenset(map(_wording, after.texts))
        if before is None:
            return

        came = [text for text in after.texts if _wording(text) not in before]
        messages = [text for text in came if len(_wording(text).split()) >= FEWEST_WORDS]
        entry = history[ran.entry] if ran.entry is not None else ""
        told = [text for text in messages if refuses(text)]
        if not told and len(came) <= MOST_NEW_TEXTS:
            told = [text for text in messages if text[:SHOWN_CHARACTERS] not in entry]
        if told:
            history.append(SAID + " ".join(f'"{quote_field(text, MOST_CHARACTERS)}"' for text in told[:MOST_MESSAGES]))


def refuses(text: str) -> bool:
    """Whether a text of a window reads as a refusal or a warning, in any of the languages of the packs."""
    return bool(_refusals().search(lang.fold(text)))


def hint(history: Sequence[str], snapshot: Snapshot | None) -> str:
    """What a planner has to know while the window still shows that it refused a step, or an empty text."""
    said = next((line for line in reversed(history) if line.startswith(SAID)), "")
    if snapshot is None or not said:
        return ""

    messages = QUOTED.findall(said)
    if any("?" in message for message in messages):      # the request answers a question, such as to replace a file
        return ""

    shown = [quote_field(text)[:SHOWN_CHARACTERS] for text in snapshot.texts]
    is_standing = any(refuses(message) and message[:SHOWN_CHARACTERS] in shown for message in messages)

    return REFUSED if is_standing else ""


@lru_cache(maxsize=1)
def _refusals() -> re.Pattern[str]:
    phrases = (str(phrase) for code in lang.available() for phrase in lang.document(code).get("refusals") or ())

    return re.compile(rf"\b(?:{'|'.join(map(re.escape, phrases))})\b")


def _wording(text: str) -> str:
    """A text without its figures: a clock or a counter that goes on says nothing new."""
    return NOT_LETTERS.sub(" ", text).strip()
