import pytest

from runtime.axtree import Snapshot
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession, action, screen as screen

from runtime import contextanswer

SAMPLES = {
    "en": (
        "what is on my screen",
        "what's on my screen",
        "what does the screen say",
        "what is on the screen",
    ),
    "es": (
        "qué hay en mi pantalla",
        "qué hay en la pantalla",
        "qué dice la pantalla",
    ),
}


class NoParseRouter(FakeRouter):
    def parse(self, *args, **kwargs):
        raise AssertionError("router.parse must not handle an exact local screen question")


class NeverPlans:
    def lookup(self, *args, **kwargs):
        raise AssertionError("a context answer must not consult remembered plans")


class WantsClose:
    def __init__(self):
        self.asked = []

    def act_now(self, text, lang):
        self.asked.append((text, lang))
        return True


def matching_text(code):
    for text in SAMPLES[code]:
        if contextanswer.matches_request(text, code):
            return text
    pytest.fail(f"no local screen question sample matched for {code}")


def make_live(router=None, cloud=None, plans=None):
    session = FakeSession()
    executor = FakeExecutor()
    command = LiveCommand(session, executor, router=router or NoParseRouter({}), cloud=cloud, plans=plans,
                          log=lambda *_: None, decide=lambda note: None)
    return command, executor, session


@pytest.mark.parametrize("code", ["en", "es"])
def test_an_exact_local_screen_question_uses_a_fresh_safe_read_and_answers_locally(code, screen):
    text = matching_text(code)
    snapshot = screen
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud, plans=NeverPlans())
    reads = []
    command._read_fresh = lambda: reads.append(snapshot) or snapshot
    events = []
    command.on_event = lambda kind, data: events.append((kind, data))
    expected = contextanswer.answer(text, code, snapshot)

    report = command.finish(text, code)

    assert reads == [snapshot] and report.answer == expected and report.finished
    assert ("answer", {"text": expected, "lang": code}) in events
    assert ("state", {"value": "idle"}) in events
    assert cloud.calls == [] and session.calls == [] and executor.ran == []
    assert command.last_run is None and command.fired == {} and command.drafter.current is None


def test_a_private_front_prevents_the_context_answer_read():
    text = matching_text("en")
    router = FakeRouter({text: [Step(0, "answer", BRAIN, None, text)]})
    command, executor, session = make_live(router=router)
    command._private_front = lambda: True
    command._read_fresh = lambda: (_ for _ in ()).throw(AssertionError("private front was read"))

    report = command.finish(text, "en")

    assert report.answer and executor.ran == [] and session.calls == []


def test_a_sensitive_snapshot_prevents_the_context_answer():
    text = matching_text("en")
    router = FakeRouter({text: []})
    command, executor, session = make_live(router=router)
    snapshot = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes", scope="sheet",
                        elements=[])
    reads = []
    command._read_fresh = lambda: reads.append(snapshot) or snapshot

    report = command.finish(text, "en")

    assert reads == [snapshot] and report.answer and executor.ran == []
    assert session.calls == []


def test_a_matching_partial_screen_question_fires_and_drafts_nothing():
    text = matching_text("en")
    command, executor, session = make_live()
    command.drafter.max_calls = 3

    command.update(text, "en", last_conf=0.5)
    command.update(text, "en", last_conf=0.5)

    assert executor.ran == [] and session.calls == []
    assert command.fired == {} and command.prev == {} and command.drafter.calls == 0


def test_a_matching_partial_screen_question_is_not_closed_early_by_the_trigger():
    text = matching_text("en")
    command, _, _ = make_live()
    trigger = WantsClose()
    command.trigger = trigger

    assert command.should_close(text, "en", 1000.0) is False
    assert trigger.asked == []
