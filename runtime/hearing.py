from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import TYPE_CHECKING

from transcription.scripts import unexpected_script

from . import lang, negation, privacy, pronunciation
from .fast import BRAIN, Router, config
from .grounding import words
from .intent_review import supports_review
from .name_recovery import MINIMUM_LENGTH as MINIMUM_RECOVERY_LENGTH

if TYPE_CHECKING:
    from collections.abc import Callable

    from transcription.second import SecondOpinion
    from .live import LiveCommand

MINIMUM_NAME_CONFIDENCE = 0.80
MINIMUM_OVERLAP = 0.70
MINIMUM_LEAD = 0.08
MAXIMUM_NAMES = 12
MAXIMUM_NAME_LENGTH = 48


def _destination(router: Router, text: str, code: str) -> str:
    if not text or negation.guard(text, code).holds or privacy.is_sensitive_text(text):
        return ""
    clauses = router.clauses(text, code)
    if len(clauses) != 1 or clauses[0][0] != "open":
        return ""
    _, width, tokens, _, _ = clauses[0]
    pack = router.pack(code)
    name = " ".join(router._clean(pack, tokens[width:]))
    if not 3 <= len(name) <= MAXIMUM_NAME_LENGTH or name in pack.references or name in pack.search_references:
        return ""
    return name if all(part.isalnum() for part in name.split()) else ""


def _nearby(router: Router, name: str) -> list[str]:
    sites, apps = config()["sites"], router._apps_index()
    catalog = sites.keys() | apps.keys()
    if not name or name in catalog:
        return []
    source = name.replace(" ", "")
    choices = []
    for label in catalog:
        if not 3 <= len(label) <= MAXIMUM_NAME_LENGTH or not label.replace(" ", "").isalpha():
            continue
        score = SequenceMatcher(None, source, label.replace(" ", "")).ratio()
        if score >= MINIMUM_OVERLAP:
            choices.append((score, label))
    choices.sort(reverse=True)
    if not choices:
        return []
    best, target = choices[0]
    contenders = [label for score, label in choices if best - score < MINIMUM_LEAD]
    if any(label in apps and label in sites for label in contenders):
        return []
    if any(sites.get(label, label) != sites.get(target, target) for label in contenders):
        return []
    return [label for _, label in choices[:MAXIMUM_NAMES]]


def _other_script(live: LiveCommand, second: SecondOpinion, audio: list, code: str) -> list[str]:
    heard = second.compare(audio, code) if callable(getattr(second, "compare", None)) else ""
    label = _destination(live.router, heard, code)
    if not label or unexpected_script(label, code):
        return []
    sites, apps = config()["sites"], live.router._apps_index()
    if (label in sites) == (label in apps):
        return []
    parsed = live.router.parse(heard, code, final=True, site=live.site)
    if len(parsed) != 1 or parsed[0].remembered:
        return []
    return [label] if parsed[0].line == live.router.resolve(label, code) else []


def _retry(live: LiveCommand, backend: object, second: SecondOpinion,
           audio: list, text: str, code: str) -> tuple[str, str] | None:
    retry = getattr(backend, "retry_names", None)
    if not callable(retry):
        return None
    name = _destination(live.router, text, code)
    screen = getattr(live, "pre_snap", None)
    if not name or screen and any(words(item.label) == words(name) for item in screen.elements):
        return None
    if unexpected_script(name, code):
        candidates = _other_script(live, second, audio, code)
    else:
        candidates = _nearby(live.router, name)
    if not candidates:
        return None

    try:
        heard = retry(audio, candidates)
    except (RuntimeError, ValueError, OSError):
        return None
    if _destination(live.router, heard, code) != candidates[0]:
        return None
    alternative = live.router.parse(heard, code, final=True, site=live.site)
    if len(alternative) != 1 or alternative[0].remembered:
        return None
    expected = live.router.resolve(candidates[0], code)
    if not expected or not expected.startswith(("open_url ", "open_app ")) or alternative[0].line != expected:
        return None
    return heard, code


def _question(code: str) -> str:
    return lang.load(code).fast.get("hearing_question") or lang.load("en").fast["hearing_question"]


@dataclass(frozen=True)
class _Match:
    command: str
    name: str


def _drops_qualifier(destination: str, choice: str) -> bool:
    spoken, proposed = destination.replace(" ", ""), choice.replace(" ", "")
    return bool(proposed and proposed != spoken and proposed in spoken)


def _compare_names(live: LiveCommand, second: SecondOpinion, audio: list, text: str,
                   code: str) -> _Match | None:
    if not callable(getattr(second, "score_names", None)):
        return None
    name = _destination(live.router, text, code)
    screen = getattr(live, "pre_snap", None)
    if not name or screen and any(words(item.label) == words(name) for item in screen.elements):
        return None
    comparison = pronunciation.prepare(live.router, text, code)
    if not comparison:
        return None
    scores = second.score_names(audio, code, comparison.phrases)
    if not scores:
        return None
    selected = comparison.select(scores)
    if _drops_qualifier(name, selected):
        return _Match("", "")
    command = pronunciation.confirmed(live.router, comparison, (selected, code))
    return _Match(command, selected)


def check_destination(live: LiveCommand, second: SecondOpinion, audio: list, text: str,
                      code: str, confidence: float, backend: object = None,
                      token_floor: float = 0.0) -> tuple[str, str] | None:
    """Recheck unresolved names and veto conflicting guesses for a weak launch."""
    session = getattr(live, "session", None)
    if not supports_review(getattr(session, "brain", None)) or negation.guard(text, code).holds:
        return None

    steps = live.router.parse(text, code, final=True, site=live.site)
    if len(steps) > 1 and steps[0].intent == "open" and steps[0].status == BRAIN:
        clauses = live.router.clauses(text, code)
        if clauses and not clauses[0][-1]:
            live.hearing_question = _question(code)
        return None
    if len(steps) != 1 or steps[0].intent != "open" or steps[0].remembered:
        return None

    step = steps[0]
    simple = not (step.control or step.ordinal or step.recipe or step.repeat)
    uncertain = step.status == BRAIN or confidence < MINIMUM_NAME_CONFIDENCE
    if not uncertain:
        return None
    app = (step.line or "").startswith("open_app ")
    if app and MINIMUM_NAME_CONFIDENCE <= token_floor <= 1.0:
        if _destination(live.router, text, code) in live.router._apps_index():
            return None

    if simple and (step.status == BRAIN or app):
        checked = _compare_names(live, second, audio, text, code)
        if checked is not None:
            if checked.command and (not step.line or step.line == live.router.resolve(checked.name, code)):
                return checked.command, code
            live.hearing_question = _question(code)
            return None

    if step.status == BRAIN and simple:
        return _retry(live, backend, second, audio, text, code)
    if not callable(getattr(second, "compare", None)):
        return None

    line = step.line or ""
    if not line.startswith(("open_url ", "open_app ")):
        return None

    heard = second.compare(audio, code)
    if not heard:
        return None
    alternatives = live.router.parse(heard, code, final=True, site=live.site)
    if len(alternatives) != 1 or alternatives[0].line != line or negation.guard(heard, code).holds:
        live.hearing_question = _question(code)
    return None


def rehear(live: LiveCommand, second: SecondOpinion, audio: list, text: str, code: str) -> tuple[str, str] | None:
    """Check the name even if the first pass missed the verb."""
    from transcription.second import SecondOpinion

    def review(heard: str, language: str) -> str:
        router = live.router
        steps = router.parse(heard, language, final=True, site=live.site)
        if len(steps) != 1 or steps[0].status != BRAIN or steps[0].intent not in ("open", "none"):
            return ""
        step = steps[0]
        if step.remembered or step.control or step.repeat or step.ordinal or step.recipe:
            return ""
        screen = getattr(live, "pre_snap", None)
        destination = _destination(router, heard, language)
        targets = {words(heard), destination}
        if screen and any(words(element.label) in targets for element in screen.elements if element.label):
            return ""

        nearby = _nearby(router, destination) if len(destination) >= MINIMUM_RECOVERY_LENGTH else []
        if nearby and nearby[0] in config()["sites"]:
            return ""

        comparison = pronunciation.replay_comparison(router, heard, language, text)
        if comparison:
            scores = second.score_names(audio, language, comparison.phrases)
            name = comparison.select(scores, replay=True)
            if name and screen and any(words(element.label) == name for element in screen.elements):
                return ""
            command = pronunciation.confirmed(router, comparison, (name, language))
            if command and not _drops_qualifier(destination, name):
                return command

        if step.intent == "open" and destination and router.understood(heard, language):
            live.hearing_question = _question(language)
        return ""

    session = getattr(live, "session", None)
    if not isinstance(second, SecondOpinion) or not supports_review(getattr(session, "brain", None)):
        return second.better(audio, text, code)
    if len(text) > pronunciation.MAXIMUM_CHARACTERS or privacy.is_sensitive_text(text):
        return second.better(audio, text, code)
    if negation.guard(text, code).holds:
        return None
    return second.better(audio, text, code, review=review)


@dataclass(frozen=True)
class Said:
    text: str
    lang: str
    command: str
    confidence: float
    token_floor: float


@dataclass(frozen=True)
class SecondHearing:
    live: LiveCommand
    second: SecondOpinion | None
    backend: object

    def of(self, said: Said, audio: list, is_wanted: Callable[[], bool]) -> tuple[str, str] | None:
        """What a sentence says once it was heard a second time, with its language; None when it is not wanted any more.

        Args:
            said: The sentence as it was heard first.
            audio: Its samples.
            is_wanted: Whether it may still run; asked again before each hearing.
        """
        if not is_wanted():
            return None
        if negation.guard(said.command, said.lang).holds:
            return said.text, said.lang

        better = rehear(self.live, self.second, audio, said.text, said.lang)
        if better is None and said.command == said.text:
            if not is_wanted():
                return None
            better = check_destination(self.live, self.second, audio, said.command, said.lang, said.confidence,
                                       self.backend, said.token_floor)

        return better or (said.text, said.lang)
