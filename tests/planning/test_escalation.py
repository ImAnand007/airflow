from __future__ import annotations

import json

import httpx

from runtime import look
from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.conversation import Conversation
from runtime.escalation import (DEFAULT_MODEL, ESCALATION_MODEL, BUILT_IN_ESCALATION_MODEL, Escalation,
                                can_escalate, rescue_rounds)
from runtime.executor import DONE, REFUSED, Result
from runtime.planner import Call, ChatBrain
from runtime.progress.tracker import STUCK, UNVERIFIED
from runtime.safety import StopFlag
from runtime.session import Report, Session


class Planner:
    cloud = True

    def __init__(self, replies, cloud=True, provider="openrouter", model=DEFAULT_MODEL):
        self.replies = iter(replies)
        self.cloud, self.provider, self.model = cloud, provider, model
        self.escalated = None
        self.models: list[str] = []
        self.escalations: list[str] = []
        self.last = Call(provider=provider, model=model)

    def plan(self, language, transcript, snapshot, history):
        model = self.escalated or self.model
        self.models.append(model)
        self.last = Call(provider=self.provider, model=model)
        return parse(next(self.replies, "done"))

    def escalate(self, model):
        self.escalated = model
        self.escalations.append(model)

    def restore(self):
        self.escalated = None


class Worker:
    dry_run = False

    def __init__(self, refuse_on=None):
        self.stop, self.lines, self.refuse_on = StopFlag(), [], refuse_on

    def run(self, action, snapshot, language, wait=True):
        self.lines.append(action.line())
        if self.refuse_on is not None and len(self.lines) == self.refuse_on:
            return Result(REFUSED, action.line(), "the user said no")
        return Result(DONE, action.line())

    def pump(self, seconds):
        return None


class Replay(Session):
    def __init__(self, screens, replies, worker=None, brain=None):
        self.screens = screens
        self.brain = brain or Planner(replies)
        self.reader = self.ex = worker or Worker()
        self.max_rounds = 12
        self.settle_s = self.generation = 0
        self.watches = None

    def log(self, message):
        return None

    def _read_front(self, heard):
        texts = self.screens[min(len(self.ex.lines), len(self.screens) - 1)]
        elements = [Element(index, "AXButton", "button", str(index), handle=index) for index in range(1, 20)]
        return Snapshot(app={"bundle_id": "test", "pid": 1}, texts=texts, elements=elements, binding=Binding("game"))

    def _window_only(self):
        return self._read_front(None)

    def _write(self, report):
        return None


class FakeProgress:
    def __init__(self, report, ineffective_run=0, has_new_effect=False):
        self.report = report
        self.ineffective_run = ineffective_run
        self.has_new_effect = has_new_effect

    def forget(self):
        self.ineffective_run = 0


def progressed(ineffective_run=0, **report_fields):
    return FakeProgress(Report(lang="en", transcript="try", **report_fields), ineffective_run)


# ------------------------------------------------------------------- the planner that may move

def test_only_the_consented_default_cloud_planner_can_be_moved():
    assert can_escalate(Planner([]))

    assert not can_escalate(Planner([], cloud=False))
    assert not can_escalate(Planner([], provider="local"))
    assert not can_escalate(Planner([], model="openai/gpt-6.3-astra"))
    assert not can_escalate(Planner([], model=ESCALATION_MODEL))


def test_the_built_in_recovery_model_is_the_accounts_balanced_recommendation():
    from runtime.intelligence.policy import recommended

    assert BUILT_IN_ESCALATION_MODEL == recommended("key", "balanced")


def test_the_rescue_bound_comes_from_the_data_file():
    assert Escalation(Planner([])).round_limit == rescue_rounds()


def test_two_ineffective_steps_in_a_row_or_a_loop_take_over_the_round():
    assert not Escalation(Planner([]), rounds=2).advance(progressed())
    assert Escalation(Planner([]), rounds=2).advance(progressed(ineffective_run=2))
    assert Escalation(Planner([]), rounds=2).advance(progressed(error=STUCK))
    assert not Escalation(Planner([]), rounds=2).advance(progressed(ineffective_run=2, error=UNVERIFIED))


def test_a_finished_refused_or_stopped_request_is_never_upgraded():
    assert not Escalation(Planner([]), rounds=2).advance(progressed(ineffective_run=2, finished=True))
    assert not Escalation(Planner([]), rounds=2).advance(progressed(ineffective_run=2, refused=True))
    assert not Escalation(Planner([]), rounds=2).advance(progressed(ineffective_run=2, stopped=True))


def test_the_rescue_is_bounded_and_the_cumulative_evidence_is_kept():
    brain = Planner([])
    escalation = Escalation(brain, rounds=2)
    report = Report(lang="en", transcript="try", no_effect_steps=2)
    progress = FakeProgress(report, 2)

    assert escalation.advance(progress)         # round one of the rescue
    assert brain.escalated == ESCALATION_MODEL
    assert report.no_effect_steps == 2          # the cumulative count is evidence, never reset
    assert escalation.advance(progress)         # round two, still within the bound
    assert not escalation.advance(progress)     # the bound is reached without an effect
    assert report.error == STUCK


def test_a_rescue_round_that_changes_the_screen_hands_the_task_back_once():
    brain = Planner([])
    escalation = Escalation(brain, rounds=3)
    progress = FakeProgress(Report(lang="en", transcript="try"), 2)

    assert escalation.advance(progress)
    progress.has_new_effect = True

    assert not escalation.advance(progress)
    assert brain.escalated is None              # the task goes on with its own model

    progress.has_new_effect = False
    progress.ineffective_run = 2
    assert not escalation.advance(progress)     # the rescue is never entered again


def test_the_upgrade_clears_only_the_loop_it_broke_out_of():
    escalation = Escalation(Planner([]), rounds=2)
    looped = Report(lang="en", transcript="try", error=STUCK, repeated="press #1")

    escalation.advance(FakeProgress(looped))

    assert not looped.error and not looped.repeated


def test_the_upgrade_does_not_erase_an_unrelated_failure():
    escalation = Escalation(Planner([]), rounds=2)
    failed = Report(lang="en", transcript="try", error=UNVERIFIED)

    escalation.advance(FakeProgress(failed, 2))

    assert failed.error == UNVERIFIED


# ------------------------------------------------------------------------- through a whole task

def test_upgrade_still_requires_a_verified_effect() -> None:
    session = Replay([["Start"]], ["press #1", "press #1", "done"])

    report = session.handle("Try", "en")

    assert not report.finished and report.error == UNVERIFIED
    assert session.brain.models[:3] == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL]


def test_upgrade_can_finish_after_a_verified_effect() -> None:
    session = Replay([["Start"], ["Start"], ["Start"], ["Changed"]], ["press #1", "press #1", "press #2", "done"])

    report = session.handle("Try", "en")

    assert report.finished and report.no_effect_steps == 2
    assert session.brain.models == [DEFAULT_MODEL, DEFAULT_MODEL, ESCALATION_MODEL, DEFAULT_MODEL]


def test_a_refused_request_ends_without_upgrading_the_planner():
    session = Replay([["Start"]] * 4, ["press #1", "press #1"], Worker(refuse_on=2))

    report = session.handle("Try", "en")

    assert report.refused and not report.finished
    assert session.brain.escalations == [] and session.brain.escalated is None


def test_a_task_that_still_fails_after_the_rescue_gives_up_with_one_upgrade():
    session = Replay([["Start"]], ["press #1"] * 8)

    report = session.handle("Try", "en")

    assert report.error == STUCK
    assert session.brain.escalations == [ESCALATION_MODEL]
    assert session.brain.models.count(DEFAULT_MODEL) == 2
    assert session.brain.models.count(ESCALATION_MODEL) == 2
    assert session.brain.escalated is None                  # put back for the next task


def test_the_next_task_starts_on_the_default_model():
    session = Replay([["Start"]], ["press #1", "press #1", "press #1", "done"])
    session.handle("Try", "en")

    session.handle("Try again", "en")                       # replies exhausted: the planner says done

    assert session.brain.models[-1] == DEFAULT_MODEL
    assert session.brain.escalated is None


# ------------------------------------------------------------------- the real planner call path

class Stream:
    def __init__(self, bodies):
        self.bodies = bodies

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        return httpx.Response(200, content=b"data: [DONE]\n\n")


def cloud_brain(bodies, **kwargs):
    brain = ChatBrain(provider="openrouter", base_url="http://fake", api_key="test-key", **kwargs)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(Stream(bodies)))
    return brain


def window():
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome"},
                    elements=[Element(1, "AXButton", "button", "Send")])


def test_the_escalated_call_uses_the_stronger_model_over_a_conversation():
    bodies = []
    brain = cloud_brain(bodies)
    conversation = Conversation("instructions")

    brain.escalate(ESCALATION_MODEL)
    list(brain.plan("en", "open the first post", window(), [], conversation=conversation))

    assert bodies[-1]["model"] == ESCALATION_MODEL
    assert brain.last.model == ESCALATION_MODEL
    assert bodies[-1]["messages"][0]["role"] == "system"
    assert "instructions" in str(bodies[-1]["messages"][0]["content"])


def test_a_picture_turn_keeps_the_planners_own_model():
    bodies = []
    brain = cloud_brain(bodies)

    brain.escalate(ESCALATION_MODEL)
    list(brain.plan("en", "open the first post", window(), [], picture="data:image/jpeg;base64,AAAA"))

    assert bodies[-1]["model"] == (look.model() or brain.model) != ESCALATION_MODEL


def test_restoring_puts_the_planner_back_on_its_own_model():
    bodies = []
    brain = cloud_brain(bodies)

    brain.escalate(ESCALATION_MODEL)
    brain.restore()
    list(brain.plan("en", "open the first post", window(), []))

    assert bodies[-1]["model"] == brain.model
    assert brain.last.model == brain.model
