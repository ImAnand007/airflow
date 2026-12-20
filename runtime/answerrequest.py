import re
from dataclasses import dataclass, field
from functools import cached_property

from . import references, safety
from . import wordchoice
from .actions import Action
from .answerevidence import check_answer, repair, visible_rows
from .answerlanguage import matches, phrases, settings
from .snapshot import Snapshot
from .employment import asks_workplace, workplace_reply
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
    _attempted: set[str] = field(default_factory=set, compare=False, repr=False)

    @property
    def word_advice(self) -> bool:
        """Whether the request asks a word game to recommend a word (text only)."""
        return wordchoice.is_advice(self.text, self.code)

    @property
    def word_action(self) -> bool:
        """Whether the request asks to play a word in a word game (a validated single word)."""
        return wordchoice.is_action(self.text, self.code)

    @property
    def advice(self) -> bool:
        """Whether the request asks for a suggestion instead of execution."""
        return self.word_advice or matches(phrases(self.code).advice, self.text)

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

        if self.workplace:
            return language.workplace_unknown

        if self.advice:
            return language.no_evidence

        if self.inspection:
            return language.inspection

        if self.word_action:
            return wordchoice.refusal(self.code)

        if self._references:
            return references.question(self.code)

        return language.blocked

    @cached_property
    def workplace(self) -> bool:
        """Whether the speaker asks for their employer on the current profile."""
        return asks_workplace(self.text, self.code)

    def employer(self, snapshot: Snapshot, reads: list[str]) -> str:
        """Read the current workplace from the screen or the current turn's page text."""
        if not self.workplace:
            return ""

        return workplace_reply(snapshot, reads, self.code)

    def needs_planner(self) -> bool:
        """Keep protected requests whole through partial and final routing."""
        return self.workplace or self.advice or self.draft or self.inspection or self.word_action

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

    def _word_language(self, snapshot: Snapshot) -> str:
        return wordchoice.game_language(snapshot.window) or self.code

    def _is_word_action(self, snapshot: Snapshot) -> bool:
        return wordchoice.is_action(self.text, self.code, snapshot.window)

    def _is_word_advice(self, snapshot: Snapshot) -> bool:
        return wordchoice.is_advice(self.text, self.code, snapshot.window)

    def record_word(self, action: Action, snapshot: Snapshot) -> None:
        """Remember a validated guess once it ran, so the same word is never played twice."""
        if not self._is_word_action(snapshot):
            return
        candidate = action.text or ''
        length = wordchoice.game_length(self.text, self.code, snapshot.window)
        if action.verb not in ('type', 'paste') or length is None:
            return
        if wordchoice.is_valid_word(candidate, length, self._word_language(snapshot)):
            self._attempted.add(fold(candidate.strip()))

    def _word_step(self, action: Action, snapshot: Snapshot) -> bool:
        """Let a word game be played only with a known single word, never a made-up sequence."""
        language = self._word_language(snapshot)
        if action.verb == 'key':
            return self._row_key_step(action)
        if action.verb == 'press':
            return self._start_step(action, snapshot, language)
        length = wordchoice.game_length(self.text, self.code, snapshot.window)
        candidate = action.text or ''

        return (length is not None and wordchoice.is_valid_word(candidate, length, language)
                and not wordchoice.is_repeat(candidate, self._attempted))

    def _row_key_step(self, action: Action) -> bool:
        """Allow a submit or clear key only once a validated word was entered."""
        return wordchoice.is_row_key(action.text or '') and bool(self._attempted)

    def _start_step(self, action: Action, snapshot: Snapshot, language: str) -> bool:
        """Allow pressing only a control that starts the game, never a letter or a submit key."""
        target = snapshot.get(action.target) if action.target is not None else None

        return target is not None and wordchoice.is_start_control(target.label, language)

    def allows(self, action: Action, snapshot: Snapshot) -> bool:
        """Restrict advice, inspection and draft steps before they can reach the executor."""
        if action.verb in ('read', 'look', 'answer', 'done', 'wait', 'scroll'):
            return True

        if action.verb in ("open_url", "type", "paste") and references.unresolved(action, snapshot, self._references):
            return False

        if self.workplace or self.advice or self._is_word_advice(snapshot) or self.inspection:
            return False

        if self._is_word_action(snapshot) and action.verb in ('type', 'key', 'paste', 'press'):
            return self._word_step(action, snapshot)

        language = phrases(self.code)
        youtube = matches(language.site, f'{self.text} {snapshot.window}')
        if self.draft or (youtube and matches(language.editor, self.text) and not self._explicit_publication()):
            return self._editor_step(action, snapshot)

        target = snapshot.get(action.target) if action.target is not None else None
        if not youtube or action.verb not in ('press', 'open') or not target:
            return True

        if not any(matches(pack.publish, target.label) for pack in settings()[1].values()):
            return True

        risk = safety.classify(action, snapshot)

        return bool(risk and risk.kind == 'send' and self._explicit_publication() and action.start is None)

    def answer(self, text: str, snapshot: Snapshot, evidence: TurnEvidence) -> str:
        """Validate screen answers without constraining general knowledge questions."""
        language = phrases(self.code)
        if self.workplace:
            return self.employer(snapshot, evidence.reads) or language.workplace_unknown

        board = matches(language.board, self.text) and not matches(language.standalone, self.text)
        if not (board or self.draft or self.inspection or evidence.requested or matches(language.screen, self.text)):
            return text.strip()

        rows = visible_rows(snapshot) + evidence.reads
        picture = evidence.picture and settings()[0].picture_is_evidence
        if board and not picture and not any(matches(f'{language.feedback}|{language.colors}', row) for row in rows):
            return language.no_evidence

        if matches(language.public, self.text) and matches(language.repositories, self.text):
            if not matches(language.public, text):
                return language.no_evidence

        check = check_answer(text, snapshot, evidence.reads, evidence.picture, self.code,
                             single_word_is_advice=self.word_advice or self._is_word_advice(snapshot))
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
