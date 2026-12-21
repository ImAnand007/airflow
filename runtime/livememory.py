from __future__ import annotations

import re
import time
from functools import lru_cache
from typing import TYPE_CHECKING

from . import memory, recollection
from .appnotes import spoken as spoken_rules, voice as rules_voice
from .executor import DONE
from .fast import READY, Step
from .lang import fold
from .live_results import REPEAT_MAX_AGE_S, _is_repeatable
from .live_types import LiveReport, _Run
from .recall import access
from .recollection import handler as recollection_handler
from .run_history import RunConditions, collect_run_lines, is_clean_request
from .session import public_action_line

if TYPE_CHECKING:
    from .world.course import Course

_ALIAS_PLACEHOLDER = re.compile(r"(\{(?:name|target)\})")
_ALIAS_WORD = re.compile(r"\w+")
_ALIAS_KINDS = ("teach", "forget")


def _alias_tokens(text: str) -> tuple[str, ...]:
    return tuple(_ALIAS_WORD.findall(fold(text)))


def _pattern_tokens(pattern: str) -> tuple[str | None, ...]:
    pieces = _ALIAS_PLACEHOLDER.split(pattern)
    tokens: list[str | None] = []
    for position, piece in enumerate(pieces):
        if position % 2:
            tokens.append(None)
            continue

        tokens.extend(_alias_tokens(piece))

    return tuple(tokens)


def _has_distinct_opening(tokens: tuple[str | None, ...]) -> bool:
    opening = 0
    for token in tokens:
        if token is None:
            break
        opening += 1

    return opening >= 2


@lru_cache(maxsize=8)
def _alias_patterns(language_code: str) -> tuple[tuple[str | None, ...], ...]:
    block = memory.config().get(language_code)
    if not isinstance(block, dict):
        return ()

    patterns: list[tuple[str | None, ...]] = []
    for kind in _ALIAS_KINDS:
        entries = block.get(kind)
        if not isinstance(entries, list):
            continue

        for entry in entries:
            if not isinstance(entry, str):
                continue

            patterns.append(_pattern_tokens(entry))

    return tuple(patterns)


def _matches_alias(words: tuple[str, ...], pattern: tuple[str | None, ...], *, can_be_partial: bool) -> bool:
    positions = {0}
    for token in pattern:
        if can_be_partial and len(words) in positions:
            return True
        if not positions:
            return False
        if token is None:
            earliest = min(positions)
            positions = set(range(earliest + 1, len(words) + 1))
            continue

        positions = {start + 1 for start in positions
                     if start < len(words) and words[start] == token}

    return len(words) in positions


def _can_be_alias(words: tuple[str, ...], pattern: tuple[str | None, ...]) -> bool:
    return _matches_alias(words, pattern, can_be_partial=_has_distinct_opening(pattern))


class LiveMemory:
    courses: list[Course]                    # what this command learned or ran, of either planner
    last_courses: list[Course] | tuple[()] = ()

    def _is_memory_speech(self, text: str, language_code: str) -> bool:
        """Whether the words are or may still become a local memory command."""
        if recollection.is_prefix(text, language_code) or spoken_rules.rule(text, language_code) is not None:
            return True

        words = _alias_tokens(text)
        if not words:
            return False

        return any(_can_be_alias(words, pattern) for pattern in _alias_patterns(language_code))

    def _standing_rule(self, text: str, language_code: str, report: LiveReport) -> bool:
        """Keep or forget a rule of the app in front instead of executing the sentence."""
        answer = rules_voice.respond(self, text, language_code)
        if answer is None:
            return False

        self._report_recollection(recollection_handler.MemoryOutcome(handled=True, answer=answer), language_code, report)
        return True

    def _recollection(self, text: str, language_code: str, report: LiveReport, *, after_alias: bool = False) -> bool:
        """Run an explicit memory command locally, except a legacy alias teach that resolves first."""
        command = recollection.parse(text, language_code)
        is_alias_candidate = command is not None and command.kind is recollection.CommandKind.REMEMBER
        if is_alias_candidate != after_alias:
            return False

        conditions = recollection_handler.MemoryConditions(
            is_dry_run=self.ex.dry_run, is_guide=self.guide.is_active(), is_stopped=self.ex.stop.is_set())
        outcome = recollection_handler.handle(text, language_code, conditions)
        if not outcome.handled:
            return False

        self._memory_turn = True
        self.last_run = None
        self._report_recollection(outcome, language_code, report)
        return True

    def _report_recollection(self, outcome: recollection_handler.MemoryOutcome, language_code: str,
                             report: LiveReport) -> None:
        report.finished = True
        if outcome.action_line:
            report.actions.append({"line": outcome.action_line, "status": outcome.status, "detail": "memory",
                                   "source": "memory", "t": 0.0, "t_done": 0.0})
            self.notify("action", line=public_action_line(outcome.action_line), status=outcome.status)
        if outcome.answer:
            report.answer = outcome.answer
            self.answers.append(outcome.answer)
            self.notify("answer", text=outcome.answer, lang=language_code)

    def _repeat(self, text: str, language_code: str) -> list[Step] | None:
        """Only replay clean, recent actions in the same app."""
        recognizes = getattr(self.router, "is_repeat", None)
        if recognizes is None or not recognizes(text, language_code):
            return None
        run = self.last_run
        if run is None or time.monotonic() - run.at > REPEAT_MAX_AGE_S:
            return []
        if not run.clean or not run.lines:
            return []
        if run.has_ids:
            return None
        if not self._same_front_app(run.bundle_id):
            return None                    # another app is in front: the words are decided as any other
        if any(not _is_repeatable(line) for line in run.lines):
            return None                    # a line outside the repeatable list: the normal cascade decides
        return [Step(0, "repeat", READY, None, text, recipe=run.lines)]

    def _same_front_app(self, bundle_id: str) -> bool:
        """Whether the app the remembered request ran in is the one in front now. No bundle id at
        all is not the same app: an unknown screen is never repeated on."""
        if not bundle_id:
            return False
        try:
            front = (self.session.reader.front() or {}).get("bundle_id", "")
        except Exception:  # noqa: BLE001  an unreadable front app is not the remembered one
            return False
        return front == bundle_id

    def _remember_run(self, report: LiveReport, complete: bool) -> None:
        """Keep the lines of the request that just finished and whether they may run again."""
        if self.ex.stop.is_set():
            self.last_run = None
            return

        conditions = RunConditions(complete, self.fired, self.acted, self.risky, report.error, report.refused,
                                    report.misfires)
        collected = collect_run_lines(report.actions, is_clean_request(conditions))

        if self.ex.stop.is_set():
            self.last_run = None
            return

        self.last_run = _Run(collected.lines, time.monotonic(), collected.has_ids, collected.is_clean,
                             self.sent_bundle_id or "")

    def _note_courses(self, report: LiveReport) -> None:
        """Make this the command that "that was wrong" is about, unless it ended with nothing done or said (overheard)."""
        if self.courses or report.actions or report.answer or report.error:
            self.last_courses = self.courses

    def _forget_last(self) -> None:
        """Drop the plan used last and what the last command taught or ran."""
        if self.plans is not None:
            self.plans.forget_last()
        courses, self.last_courses = self.last_courses, ()
        for course in reversed(courses):
            course.forget()

    def _leave_courses(self) -> None:
        """Leave nothing to correct, nor a learning that is not written yet: the history was cleared."""
        courses, self.last_courses = self.last_courses, ()
        for course in courses:
            course.leave()

    def _front_bundle_id(self) -> str:
        """The bundle id of the app in front, or "" when it cannot be read."""
        try:
            return str((self.session.reader.front() or {}).get("bundle_id") or "")
        except Exception:  # noqa: BLE001  no front app means no app to remember
            return ""

    def _count_uses(self, language_code: str) -> None:
        """A taught name counts as used once per command, and only when its action happened."""
        if self.memory is None or self.ex.dry_run or self.ex.stop.is_set():
            return
        done = {line for line, status, *_ in self.results if status == DONE}
        for index, name in self.remembered.items():
            if self.fired.get(index) not in done or self.ex.stop.is_set():
                continue

            self._count_use(name, self.fired_text[index], language_code)

    def _count_use(self, name: str, line: str, language_code: str) -> None:
        """Record one use of a taught name, with the language of its action."""
        if self.guide.is_active() or not access.trusted() or self.ex.stop.is_set():
            return
        try:
            language = self.router.language(line, language_code)
            if self.guide.is_active() or not access.trusted() or self.ex.stop.is_set():
                return
            self.memory.note_use(name, language)
        except OSError as error:
            self.notify("error", message=f"the memory could not be saved: {error}")

    def _taught(self, text: str, language_code: str, report: LiveReport) -> bool:
        """Remember or forget a taught name instead of executing the sentence. A dry run remembers nothing."""
        if self.memory is None or self.fired:
            return False
        language = self.router.language(text, language_code)
        name = memory.parse_forget(text, language)
        teaches = name is None and memory.parse_teach(text, language) is not None
        if name is None and not teaches:
            return False
        if self.ex.stop.is_set():
            return False
        if self.guide.is_active() or not access.trusted():
            refusal = recollection_handler.MemoryOutcome(
                handled=True, answer=recollection_handler.message(language, "refused"))
            self._report_recollection(refusal, language, report)
            return True
        try:
            if self.ex.dry_run:
                line, status = (f'forget "{name}"' if name is not None else "remember"), "dry_run"
            elif name is not None:
                line, status = f'forget "{name}"', DONE if self.memory.forget(name, language) else "failed"
            else:
                target = self.memory.teach(text, language, self._resolve_unless_stopped)
                if target is None:
                    return False                                  # it names nothing we can open: not a lesson
                line, status = "remember: " + target, DONE
        except OSError as error:
            line, status = "remember", "failed"
            self.notify("error", message=f"the memory could not be saved: {error}")
        report.actions.append({"line": line, "status": status, "detail": "memory", "source": "memory", "t": 0.0,
                               "t_done": 0.0})
        report.finished = True
        self.notify("action", line=public_action_line(line), status=status)
        return True

    def _finish_memory_turn(self, report: LiveReport) -> LiveReport:
        """Close a local memory turn without activity, buttons, drafts, history or usage state."""
        self._memory_turn = True
        self._memory_speech = True
        self.last_run = None
        self.activity.clear()
        self._button_document = None
        self.local_drafts.reset()
        self._drop_drafts()
        self.notify("state", value="idle")
        return report

    def _resolve_unless_stopped(self, target: str, target_code: str) -> str | None:
        """Resolve a taught name only if the request has not been stopped."""
        line = self.router.resolve(target, target_code)
        return None if self.ex.stop.is_set() else line
