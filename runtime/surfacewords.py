from __future__ import annotations

from . import ground, lang as L
from . import vision
from .deixis.enums import Deed
from .deixis.vocabulary import vocabulary
from .host import crop

# What is drawn on a surface has no name, but much of it has words on it: a button that says
# "Pause", a box that says "Voz". When a request says to press something by the words that are on
# it, those words are read on this Mac and the place is clicked: no model is asked and no picture
# leaves. Reading a 1512 x 784 point surface took 65 ms (measured live, 17 Dec 2026), against the
# 0.5 to 0.8 s a planner takes to say where to click.
RECOGNITION_LEVEL = "accurate"       # fast took 15 ms and read these too, but it misreads a C as a G in some fonts
SHORTEST_WORD_IN_LETTERS = 3         # a drawn "a" or "el" is not what anybody asks for; "ok" is the one short word that is
SHORT_NAMES = ("ok",)
VERB_WITHIN_WORDS = 3                # "che, por favor apretá ...": where the verb may come


def pressed_words(text: str, code: str) -> set[str] | None:
    """The words said after a verb that asks to press something; None when the clause asks for
    anything else."""
    words = _words(text)
    for start in range(min(VERB_WITHIN_WORDS, len(words))):
        for phrase, deed in vocabulary(code).deeds:
            if deed is Deed.PRESS and tuple(words[start:start + len(phrase)]) == phrase:
                rest = set(words[start + len(phrase):])
                return rest or None
    return None


def drawn(pid: int, frame: list, grab=vision.grab, read=vision.read_text, allowed=vision.available) -> list[tuple[str, list[float]]]:
    """[(text, [x, y, width, height] on the screen)] for what can be read on the part of the window
    of `pid` that `frame` covers. Empty when the screen may not be looked at; never raises."""
    try:
        if not ground.is_frame(frame) or not allowed():
            return []
        image, window = grab(pid)
        if image is None or not ground.is_frame(window) or not ground.inside(window, frame[:2]):
            return []
        if any(frame[i] + frame[i + 2] > window[i] + window[i + 2] for i in range(2)):
            return []
        cropped = crop.crop_in_points(image, window, frame)
        if cropped is None:
            return []
        found = read(cropped.image, vision.settings()["languages"], level=RECOGNITION_LEVEL)
    except Exception:  # noqa: BLE001 - what cannot be read is left to whoever is asked next
        return []
    return [
        (text, [cropped.frame[0] + box[0] * cropped.frame[2], cropped.frame[1] + box[1] * cropped.frame[3],
                box[2] * cropped.frame[2], box[3] * cropped.frame[3]])
        for text, box in found if ground.is_frame(box) and all(0 <= box[i] < box[i] + box[i + 2] <= 1 for i in range(2))
    ]


def named(texts: list[tuple[str, list[float]]], said: set[str]) -> tuple[str, list[float]] | None:
    """The one drawn text every word of which was said, and the most words when several are; None
    when nothing matches or two places match as well, which only a look can tell apart."""
    identifiers = {word for word in said if _is_identifier(word)}

    best, most = [], 0
    for text, place in texts:
        if not ground.is_frame(place):
            return None
        words = _words(text)
        if not words or not identifiers <= set(words) <= said or not (identifiers or _is_a_name(words)):
            continue
        if len(words) > most:
            best, most = [(text, place)], len(words)
        elif len(words) == most and not any(_same_place(place, other) for _, other in best):
            best.append((text, place))
    return best[0] if len(best) == 1 else None


def _is_identifier(word: str) -> bool:
    return any(character.isalpha() for character in word) and any(character.isdigit() for character in word)


def _is_a_name(words: list[str]) -> bool:
    return any(len(word) >= SHORTEST_WORD_IN_LETTERS for word in words) or " ".join(words) in SHORT_NAMES


def _same_place(a: list[float], b: list[float]) -> bool:
    """Whether two boxes are one drawn text read twice (a line, and the word that is all of it)."""
    return abs((a[0] + a[2] / 2) - (b[0] + b[2] / 2)) <= max(a[2], b[2]) / 2 and abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) <= max(a[3], b[3]) / 2


def _words(text: str) -> list[str]:
    return ["".join(char for char in word if char.isalnum()) for word in L.fold(text).split() if any(char.isalnum() for char in word)]
