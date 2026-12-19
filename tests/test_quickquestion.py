from collections.abc import Iterator

import pytest

from benchmark.challenges.desktop import router
from benchmark.challenges.quick import check, requests
from runtime.actions import Action
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Snapshot
from runtime.safety import StopFlag
from runtime.session import Report, Session

QUESTION_EXAMPLES = (
    ("es", "¿Dónde trabajo?"),
    ("es", "¿En qué empresa trabajo?"),
    ("es", "¿Cuál es mi empleador?"),
    ("es", "¿Podrías decirme dónde trabajo?"),
    ("es", "¿En qué empresa laburo?"),
    ("es", "¿Me podés decir para qué compañía trabajo?"),
    ("es", "¿Para qué compañía trabajo?"),
    ("es", "Che, ¿en qué empresa laburo?"),
    ("es", "Disculpá, ¿me podés decir para qué empleador trabajo?"),
    ("es", "Decime para qué empresa trabajo"),
    ("es", "¿Podés decirme en qué compañía trabajo?"),
    ("es", "Necesito saber dónde trabajo"),
    ("es", "¿Me decís cuál es mi empleador?"),
    ("es", "Por favor, ¿podrías decirme en qué empresa trabajo?"),
    ("es", "¿Para quién laburo?"),
    ("es", "¿Cómo se llama mi empresa?"),
    ("es", "En qué empresa trabajar"),
    ("es", "¿Dónde trabajar?"),
    ("es", "¿Dónde estoy trabajando actualmente?"),
    ("es", "¿Quién es mi empleador actual?"),
    ("es", "Necesito que me digas dónde trabajo"),
    ("es", "¿Cuál es el nombre de mi empresa?"),
    ("en", "Where do I work?"),
    ("en", "What company do I work for?"),
    ("en", "Who is my employer?"),
    ("en", "Could you tell me where I work?"),
    ("en", "What company do I work at?"),
    ("en", "Can you tell me which company I work for?"),
    ("en", "Which company do I work for?"),
    ("en", "Hey, what company do I work for?"),
    ("en", "Excuse me, can you tell me which employer I work for?"),
    ("en", "Please tell me what company I work at."),
    ("en", "Excuse me, where am I working right now?"),
    ("en", "Who's my current employer?"),
    ("en", "What's my employer?"),
    ("en", "I need to know which company I work for"),
    ("en", "Do you know where I work?"),
    ("en", "Who employs me?"),
    ("en", "What company do I currently work for?"),
    ("en", "I'd like to know where I work"),
    ("en", "Which company am I employed by?"),
    ("en", "What is my employer's name?"),
    ("en", "Where am I employed?"),
    ("en", "Can you remind me where I work?"),
)

NEGATIVE_EXAMPLES = (
    ("en", "Open the company page"),
    ("en", "Where is my work folder?"),
    ("en", "Tell me where I work and open Safari"),
    ("en", "Search for jobs at what company do I work for"),
    ("en", "What company do I work for tomorrow?"),
    ("en", "Who is my employer's assistant?"),
    ("en", "Where do I work out?"),
    ("en", "Who do I work with?"),
    ("es", "Abrí la empresa donde trabajo"),
    ("es", "Buscá trabajo en Google"),
    ("es", "Quiero trabajar"),
    ("es", "Cambiá mi empleador"),
    ("es", "¿Dónde está mi empresa?"),
    ("es", "Decime dónde trabajo y abrí Safari"),
    ("es", "¿Cuál es mi jefe?"),
    ("es", "Mostrame dónde trabajo"),
    ("es", "¿Dónde trabajo en la empresa?"),
)

PROFILE_EXAMPLES = (
    ("es", "¿Me podés decir para qué compañía trabajo?", "Empresa actual: Taller Aurora",
     "Taller Aurora"),
    ("en", "Excuse me, can you tell me which employer I work for?",
     "Current company: Northwind Studio", "Northwind Studio"),
)


class FakePlanner:
    last = None

    def plan(
        self, language: str, command: str, screen: Snapshot, history: list[str],
    ) -> Iterator[Action]:
        """Fail if a workplace question reaches the planner."""
        raise AssertionError("the planner is not needed")


class FakeExecutor:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.actions: list[Action] = []

    def run(self, action: Action, snapshot: Snapshot, language: str) -> None:
        """Record any action the session allows."""
        self.actions.append(action)


class FakeSession(Session):
    def _write(self, report: Report) -> None:
        self.report = report


@pytest.mark.parametrize(("code", "question"), QUESTION_EXAMPLES)
def test_workplace_questions_route_to_the_profile_answer(code: str, question: str) -> None:
    """Whole questions about the speaker's employer use the profile answer path."""
    request = AnswerRequest(question, code)

    assert request.workplace and request.needs_planner()


@pytest.mark.parametrize(("code", "question"), QUESTION_EXAMPLES)
def test_workplace_questions_never_allow_actions(code: str, question: str) -> None:
    """A question about the employer is read-only and cannot press anything."""
    request = AnswerRequest(question, code)

    assert not request.allows(Action("press", 1), Snapshot(app={}))


@pytest.mark.parametrize(("code", "question"), NEGATIVE_EXAMPLES)
def test_unrelated_requests_do_not_match_the_workplace_question(code: str, question: str) -> None:
    """Commands that merely mention work or an employer stay separate."""
    assert not AnswerRequest(question, code).workplace


@pytest.mark.parametrize(("code", "question", "row", "company"), PROFILE_EXAMPLES)
def test_workplace_question_answers_from_profile_evidence(
    code: str, question: str, row: str, company: str,
) -> None:
    """The answer names the employer only when the profile row backs it."""
    request = AnswerRequest(question, code)
    snapshot = Snapshot(app={}, texts=[row])

    answer = request.answer("ignored", snapshot, TurnEvidence([], False, True))

    assert company in answer


def test_offline_question_cases_pass_the_quick_rules() -> None:
    """Every question-family fixture resolves with the offline fake router."""
    cases = [task for task in requests() if task.family == "question"]
    results = [check(task, router(task.lang)) for task in cases]

    assert cases and all(result.ok and not result.early_conflict for result in results)


@pytest.mark.parametrize(("code", "question", "row", "company"), PROFILE_EXAMPLES)
def test_fake_hosts_answer_workplace_without_actions(
    code: str, question: str, row: str, company: str,
) -> None:
    """A fake planner and executor are never used to answer the employer question."""
    planner = FakePlanner()
    executor = FakeExecutor()
    session = FakeSession(planner, executor, None)

    report = session.handle(question, code, first_snap=Snapshot(app={}, texts=[row]))

    assert report.finished and company in report.answer
    assert not report.actions and not executor.actions
