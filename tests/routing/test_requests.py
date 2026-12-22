from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from runtime import me
from runtime.actions import parse_line
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.live_types import LiveReport
from runtime.result import DONE
from runtime.session import Report
from tests.support.live_fakes import FakeExecutor, FakeSession, action, screen as screen

REQUESTS = yaml.safe_load(Path(__file__).with_name("requests.yaml").read_text(encoding="utf-8"))
APPS = {name: f"/Example/{name}.app" for name in ("notes", "notas", "safari", "calculator", "calculadora")}
PAGE = "http://127.0.0.1:8000/page.html"
UNNAMED_APP = 'open_app "Music"'
ONE_PRESS = "press #3"


class SureSelector(FakeSession):
    """The worst case of the local selector: always sure of one line, whatever it was asked."""

    def __init__(self, line: str) -> None:
        super().__init__()
        self.guess = parse_line(line)

    def handle(self, transcript: str, lang: str, *args: object, forbid: Iterable[str] = (), permit=None,
               look: bool = False, **options: object) -> Report:
        """Answer with the guess, blocked when the clause may not use its verb."""
        report = Report(lang=lang, transcript=transcript)
        if look:
            return report

        self.calls.append(transcript)
        may_run = self.guess.verb not in forbid or (permit is not None and permit(self.guess))
        report.actions = [action(self.guess.line(), DONE if may_run else "blocked")]

        return report


class RecordingPlanner(FakeSession):
    """A planner that finishes at once and keeps the verbs each request forbade it."""

    def __init__(self) -> None:
        super().__init__()
        self.forbidden: list[tuple[str, ...]] = []

    def handle(self, transcript: str, lang: str, *args: object, forbid: Iterable[str] = (), history=None,
               **options: object) -> Report:
        """Record the request and say there is nothing left to do."""
        self.calls.append((transcript, list(history or [])))
        self.forbidden.append(tuple(forbid))

        return Report(lang=lang, transcript=transcript, finished=True)


@dataclass
class Outcome:
    report: LiveReport
    ran: list[str]
    selected: list[str]
    planner: RecordingPlanner

    @property
    def planned(self) -> list[str]:
        return [transcript for transcript, _ in self.planner.calls]

    @property
    def history(self) -> list[list[str]]:
        return [lines for _, lines in self.planner.calls]

    @property
    def forbidden(self) -> list[tuple[str, ...]]:
        return self.planner.forbidden


def _ask(text: str, code: str, guess: str = ONE_PRESS, is_deliberate: bool = True, heard_first: str = "",
         is_dry_run: bool = False) -> Outcome:
    selector, executor, planner = SureSelector(guess), FakeExecutor(dry_run=is_dry_run), RecordingPlanner()
    router = Router(apps_index=lambda: APPS, is_folder=lambda path: True,
                    apps_resolve=lambda name, **options: (APPS[name.lower()], "exact") if name.lower() in APPS else None)
    command = LiveCommand(selector, executor, router=router, log=lambda *_: None, cloud=planner,
                          decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))
    command.deliberate = is_deliberate
    command.site = command.site0 = PAGE
    try:
        if heard_first:
            command.update(heard_first, code, quiet_ms=1000)
            command.q.join()
        report = command.finish(text, code)
    finally:
        command.close()

    return Outcome(report, executor.ran, selector.calls, planner)


def _rows(who: str) -> list[tuple[str, str]]:
    return [(text, code) for code, texts in REQUESTS[who].items() for text in texts]


@pytest.mark.parametrize(("text", "code"), _rows("planner"))
def test_a_goal_a_whole_set_or_a_limit_is_only_asked_of_the_planner(text: str, code: str) -> None:
    outcome = _ask(text, code)

    assert outcome.planned == [text]
    assert outcome.selected == [] and outcome.ran == [] and not outcome.report.answer


@pytest.mark.parametrize(("text", "code"), _rows("planner"))
def test_the_planner_decides_on_the_same_requests_when_nobody_held_the_key(text: str, code: str) -> None:
    outcome = _ask(text, code, is_deliberate=False)

    assert outcome.planned == [text] and outcome.ran == []


@pytest.mark.parametrize(("text", "code"), _rows("held"))
def test_a_prohibition_alone_or_a_request_taken_back_is_not_acted_on(text: str, code: str) -> None:
    outcome = _ask(text, code)

    assert outcome.report.answer
    assert outcome.planned == [] and outcome.selected == [] and outcome.ran == []


@pytest.mark.parametrize(("text", "code"), _rows("selector"))
def test_one_step_on_the_screen_stays_with_the_local_selector(text: str, code: str) -> None:
    outcome = _ask(text, code)

    assert outcome.selected == [text] and outcome.planned == []


@pytest.mark.parametrize(("text", "code"), _rows("rules"))
def test_what_the_rules_know_asks_no_model(text: str, code: str) -> None:
    outcome = _ask(text, code)

    assert outcome.ran and outcome.selected == [] and outcome.planned == []


@pytest.mark.parametrize(("text", "code"), _rows("selector"))
def test_an_app_the_request_does_not_name_is_never_opened_on_a_local_guess(text: str, code: str) -> None:
    outcome = _ask(text, code, guess=UNNAMED_APP)

    assert [line["status"] for line in outcome.report.actions if line["line"] == UNNAMED_APP] == ["blocked"]
    assert outcome.planned == [text]


@pytest.mark.parametrize(("text", "code"), [
    ("pasá a Music", "es"), ("switch to Music", "en"), ("mostrame los discos", "es"), ("open my records", "en"),
])
def test_a_local_guess_opens_the_app_the_request_names_or_asks_to_open(text: str, code: str) -> None:
    outcome = _ask(text, code, guess=UNNAMED_APP)

    assert outcome.selected == [text] and outcome.planned == []


def test_the_planner_may_open_what_a_local_guess_may_not() -> None:
    outcome = _ask("search for pizza recipes", "en", guess=UNNAMED_APP)

    assert outcome.forbidden == [()]


def test_a_long_sentence_nobody_addressed_gives_the_planner_no_hands() -> None:
    outcome = _ask("we should tell grandma about the dinner on Friday with everybody", "en", is_deliberate=False)

    assert "press" in outcome.forbidden[0] and "open_app" in outcome.forbidden[0]


def test_a_limit_said_after_a_part_already_ran_reaches_the_planner_with_that_part() -> None:
    text = "abrí Notas y no abras Safari"
    outcome = _ask(text, "es", heard_first="abrí Notas")

    assert outcome.ran == ['open_app "notas"']
    assert outcome.planned == [text] and outcome.history == [outcome.ran]
    assert not outcome.report.error and not outcome.report.answer


def test_a_dry_run_holds_a_request_with_a_limit_because_no_planner_reads_it() -> None:
    outcome = _ask("fill in the form but don't send it", "en", is_dry_run=True)

    assert outcome.report.answer and outcome.planned == [] and outcome.ran == []
