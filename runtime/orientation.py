from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from .grounding import MINIMUM_LEAD, MINIMUM_SINGLE, local_encoder
from .lang import ROOT, fold

MAXIMUM_WORDS = 12


@dataclass(frozen=True)
class Language:
    pattern: re.Pattern[str]
    reply: str
    window: str
    unavailable: str
    questions: tuple[str, ...]
    present: frozenset[str]
    identity: tuple[str, ...]
    alternatives: tuple[str, ...]


@cache
def _packs() -> dict[str, Language]:
    data = yaml.safe_load(Path(ROOT, "data", "orientation.yaml").read_text(encoding="utf-8"))
    return {
        code: Language(re.compile(row["request"]), row["reply"], row.get("window", "{app} · {title}"),
                       row["unavailable"], tuple(row.get("question", ())),
                       frozenset(map(fold, row.get("present", ()))), tuple(row.get("identity", ())),
                       tuple(row.get("other", ())))
        for code, row in data.items()
    }


def matches(normalized: str, code: str) -> bool:
    """Recognize short questions about the foreground without running a model."""
    language = _packs().get(code)
    return bool(language and language.pattern.fullmatch(normalized))


def inferred(text: str, code: str, brain: object) -> bool:
    """Compare an unresolved question to foreground and competing intents locally."""
    language = _packs().get(code)
    encoder = local_encoder(brain)
    if not encoder or not language or not language.questions:
        return False

    question = fold(text).strip(" ¿?¡!.")
    if len(question.split()) > MAXIMUM_WORDS or not re.fullmatch(r"[\w ]+", question):
        return False
    if not any(question.startswith(word + " ") for word in language.questions):
        return False

    if not language.present.intersection(question.split()):
        return False

    labels = [*language.identity, *language.alternatives]
    scores = encoder.similarities(text, labels)
    if len(scores) != len(labels) or not all(math.isfinite(score) for score in scores):
        return False

    boundary = len(language.identity)
    best = max(scores[:boundary])
    return best >= MINIMUM_SINGLE and best - max(scores[boundary:]) >= MINIMUM_LEAD


def describe(code: str, app: str, title: str) -> str:
    """Format verified foreground metadata without app-specific assumptions."""
    language = _packs()[code]
    if not app:
        return language.unavailable
    if not title or fold(app) == fold(title):
        return language.reply.format(app=app)

    return language.window.format(app=app, title=title)
