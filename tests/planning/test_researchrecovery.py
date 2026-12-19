from __future__ import annotations

import pytest

from runtime.escalation import DEFAULT_MODEL, ESCALATION_MODEL, ResearchRecovery, can_escalate
from runtime.planner import Call
from tests.planning.test_researchnote_session import PAGE_TEXT, CloudPlanner, Reader, ResearchSession

COMMAND = "Research bread on the web and write the results in a note in Apple Notes"
NOTE = "Bread\\n" + PAGE_TEXT["en"] + "\\nSource: https://example.com/bread"
FULL_NOTE = 'type "' + NOTE + '"'


class MovablePlanner(CloudPlanner):
    def __init__(self, replies: list[str], *, provider: str = "openrouter",
                 model: str = DEFAULT_MODEL) -> None:
        super().__init__(replies)
        self.provider = provider
        self.model = model
        self.escalated: str | None = None
        self.escalations: list[str] = []
        self.restores = 0
        self.models: list[str] = []

    def plan(self, lang, transcript, snap, history, notes=None):
        model = self.escalated or self.model
        self.models.append(model)
        self.last = Call(provider=self.provider, model=model)

        return super().plan(lang, transcript, snap, history, notes)

    def escalate(self, model: str) -> None:
        self.escalated = model
        self.escalations.append(model)

    def restore(self) -> None:
        self.restores += 1
        self.escalated = None


def test_research_recovery_upgrades_once_after_two_consecutive_public_corrections() -> None:
    brain = MovablePlanner([])
    recovery = ResearchRecovery(brain)

    assert not recovery.record_rejection(True)
    assert recovery.record_rejection(True)
    assert brain.escalations == [ESCALATION_MODEL]
    assert not recovery.record_rejection(True)


def test_research_recovery_resets_the_streak_on_an_accepted_or_private_turn() -> None:
    brain = MovablePlanner([])
    recovery = ResearchRecovery(brain)

    assert not recovery.record_rejection(True)
    recovery.accepted()
    assert not recovery.record_rejection(True)
    assert not recovery.record_rejection(False)
    assert not recovery.record_rejection(True)
    assert brain.escalations == []


def test_two_consecutive_rejected_public_corrections_use_one_upgrade_and_same_cap() -> None:
    planner = MovablePlanner(["done", "done", "done", "done"])
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))

    report = session.handle(COMMAND, "en")

    assert report.error and not report.finished
    assert planner.models == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL]
    assert planner.escalations == [ESCALATION_MODEL]
    assert planner.restores == 1
    assert planner.escalated is None


def test_research_recovery_restores_the_planner_for_the_next_task() -> None:
    planner = MovablePlanner(["done", "done", "done", "done", "done", "done"])
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))
    session.handle(COMMAND, "en")
    first_task_models = len(planner.models)

    session.handle(COMMAND, "en")

    assert first_task_models == 3
    assert planner.models[first_task_models:first_task_models + 3] == [
        DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL,
    ]
    assert planner.restores == 2
    assert planner.escalated is None


def test_a_research_task_that_succeeds_after_the_upgrade_still_restores_the_planner() -> None:
    planner = MovablePlanner(["done", "done", "read", 'open_app "Notes"', FULL_NOTE])
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))

    report = session.handle(COMMAND, "en")

    assert report.finished and not report.error
    assert planner.escalations == [ESCALATION_MODEL]
    assert planner.restores == 1
    assert planner.escalated is None


def test_private_research_rejections_never_upgrade_the_planner() -> None:
    private = 'open_url "file:///private"'
    planner = MovablePlanner([private, private, private])
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))

    report = session.handle(COMMAND, "en")

    assert report.error and not report.finished
    assert planner.escalations == []
    assert planner.models == [DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL]
    assert planner.restores == 1


def test_a_private_rejection_breaks_a_public_correction_streak() -> None:
    private = 'open_url "file:///private"'
    planner = MovablePlanner(["done", private, "done", "done", "done"])
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))

    report = session.handle(COMMAND, "en")

    assert report.error and not report.finished
    assert planner.escalations == []


def test_a_failed_note_write_never_upgrades_even_after_a_public_correction() -> None:
    reader = Reader(PAGE_TEXT["en"])
    reader.selected = "old"
    planner = MovablePlanner(["read", 'open_app "Notes"', 'type "Bread"', FULL_NOTE])
    session = ResearchSession(planner, reader)

    report = session.handle(COMMAND, "en")

    assert report.error and not report.finished
    assert planner.models == [DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL, DEFAULT_MODEL]
    assert planner.escalations == []
    assert planner.restores == 1


@pytest.mark.parametrize(("provider", "model"), [("local", DEFAULT_MODEL), ("openrouter", ESCALATION_MODEL)])
def test_an_ineligible_planner_is_never_upgraded_or_restored(provider: str, model: str) -> None:
    planner = MovablePlanner(["done", "done", "done"], provider=provider, model=model)
    session = ResearchSession(planner, Reader(PAGE_TEXT["en"]))

    assert not can_escalate(planner)

    report = session.handle(COMMAND, "en")

    assert report.error and not report.finished
    assert planner.escalations == []
    assert planner.models == [model, model, model]
    assert planner.restores == 0
