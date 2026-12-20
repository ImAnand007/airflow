import re
from dataclasses import dataclass
from functools import cached_property

from . import references, safety
from .actions import Action
from .answerevidence import check_answer, repair
from .answerlanguage import matches, phrases, settings
from .snapshot import Snapshot
from .lang import fold
from .risklabels import is_protected, is_terminal


@dataclass(frozen=True)
class TurnEvidence:
    reads: list[str]
    picture: bool
    requested: bool


@dataclass(frozen=True)
class AnswerRequest:
    text: str
    code: str

    @property
    def advice(self) -> bool:
        """Whether the request asks for a suggestion instead of execution."""
        return matches(phrases(self.code).advice, self.text)

    @property
    def draft(self) -> bool:
        """Keep drafting and inspection separate from submission."""
        language = phrases(self.code)

        return (matches(language.field, self.text) and matches(language.draft, self.text)
                and not self.inspection and not self._explicit_publication())

    @property
    def inspection(self) -> bool:
        """Whether the request only reads an editor field and must not change it."""
        language = phrases(self.code)
        targets = f'{language.field}|{language.editor}'

        return (matches(targets, self.text) and matches(language.inspect, self.text)
                and not self._explicit_publication())

    def _explicit_publication(self) -> bool:
        return bool(re.fullmatch(phrases(self.code).explicit, fold(self.text).strip(' .!?')))

    @cached_property
    def _references(self) -> frozenset[str]:
        return references.unquoted(self.text, self.code)

    def abstention(self) -> str:
        """Give the localized reason for stopping an unsafe plan."""
        language = phrases(self.code)

        if self.field_labels:
            return language.no_evidence

        if self.advice:
            return language.no_evidence

        if self.inspection:
            return language.inspection

        if self._references:
            return references.question(self.code)

        return language.blocked

    @cached_property
    def field_labels(self) -> frozenset[str]:
        """Resolve a spoken field across all supported interface languages."""
        language = phrases(self.code)
        question = " ".join(re.findall(r"\w+", fold(self.text)))
        match = re.fullmatch(language.lookup, question)
        if not match:
            return frozenset()

        for field, labels in language.fields.items():
            if match["field"] in labels:
                return frozenset(label for pack in settings()[1].values() for label in pack.fields.get(field, ()))

        return frozenset()

    def field_answer(self, snapshot: Snapshot, reads: list[str]) -> str:
        """Read a single unambiguous field from noneditable content."""
        labels = [element.label for element in snapshot.elements
                  if element.kind in {"text", "statictext", "row", "cell", "heading", "group"}
                  and not element.offscreen and not element.secure and element.region not in {"navigation", "banner"}]
        answers = set()
        for row in [*labels, *snapshot.texts, *reads]:
            for line in row.splitlines():
                label, _, answer = line.partition(":")
                if fold(label.strip()) in self.field_labels and answer.strip():
                    answers.add(answer.strip())

        return answers.pop() if len(answers) == 1 else ""

    def needs_planner(self) -> bool:
        """Keep protected requests whole through partial and final routing."""
        return bool(self.field_labels) or self.advice or self.draft or self.inspection

    def _editor_step(self, action: Action, snapshot: Snapshot) -> bool:
        if action.start is not None or action.verb not in ('focus', 'type', 'paste', 'press'):
            return False

        target = snapshot.get(action.target) if action.target is not None else None
        if action.target is None and action.verb in ('type', 'paste'):
            focused = [element for element in snapshot.elements if element.focused]
            target = focused[0] if len(focused) == 1 else None

        if not target or not target.enabled or target.offscreen or target.seen:
            return False

        if is_protected(target) or is_terminal(target):
            return False

        label = fold(target.label).strip(" .…")
        if target.role in ('AXTextField', 'AXTextArea'):
            if target.subrole == "AXSearchField" or target.kind == "searchfield":
                return False
            if matches(phrases(self.code).comment, self.text):
                return any(re.fullmatch(f"{pack.comment}|{pack.reveal}", label) for pack in settings()[1].values())
            return True

        return action.verb == 'press' and target.role == 'AXButton' and any(
            re.fullmatch(pack.reveal, label) for pack in settings()[1].values()
        )

    def allows(self, action: Action, snapshot: Snapshot) -> bool:
        """Restrict advice, inspection and draft steps before they can reach the executor."""
        if action.verb in ('read', 'look', 'answer', 'done', 'wait', 'scroll'):
            return True

        if action.verb in ("open_url", "type", "paste") and references.unresolved(action, snapshot, self._references):
            return False

        if bool(self.field_labels) or self.advice or self.inspection:
            return False

        if self.draft:
            return self._editor_step(action, snapshot)

        if matches(phrases(self.code).no_submission, self.text):
            risk = safety.classify(action, snapshot)
            return not (risk and risk.kind == "send")

        return True

    def answer(self, text: str, snapshot: Snapshot, evidence: TurnEvidence) -> str:
        """Validate screen answers without constraining general knowledge questions."""
        language = phrases(self.code)
        if self.field_labels:
            return self.field_answer(snapshot, evidence.reads) or language.no_evidence

        if not (self.advice or self.draft or self.inspection or evidence.requested or matches(language.screen, self.text)):
            return text.strip()

        if matches(language.public, self.text) and any(character.isdigit() for character in text):
            if not matches(language.public, text):
                return language.no_evidence

        check = check_answer(text, snapshot, evidence.reads, evidence.picture, self.code,
                             single_word_is_advice=self.advice)
        if not check.any_evidence and self.advice:
            return language.no_evidence

        if check.all_facts_backed:
            return check.answer

        supported = [claim for claim in check.claims if claim.has_evidence and claim.is_fact]
        if not supported:
            return check.suggestion

        rejected = [claim.text for claim in check.claims if not claim.has_evidence]
        if len(rejected) == 1 and len(supported) + 1 == len(check.claims):
            corrected = repair(check.answer, rejected[0], self.code)
            if corrected != check.answer:
                return corrected

        return language.repaired + ' '.join(claim.text for claim in supported)
