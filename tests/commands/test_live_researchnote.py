import pytest

from runtime.live import LiveCommand
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession, action

from runtime import researchnote

SAMPLES = {
    "en": (
        "research the best coffee makers and write the results in Apple Notes",
        "do web research on coffee makers and write a note in Notes",
        "look up coffee makers online and write the results into Apple Notes",
    ),
    "es": (
        "investigá las mejores cafeteras en internet y escribí una nota en Notas",
        "investiga cafeteras en la web y escribí el resultado en Apple Notes",
        "averiguá cafeteras en internet y anotá el resultado en Notas",
    ),
}


class NoParseRouter(FakeRouter):
    def parse(self, *args, **kwargs):
        raise AssertionError("router.parse must not handle a research note request")


class RefusingCloud(Cloud):
    def handle(self, *args, **kwargs):
        report = super().handle(*args, **kwargs)
        report.refused = True
        return report


class WantsClose:
    def __init__(self):
        self.asked = []

    def act_now(self, text, lang):
        self.asked.append((text, lang))
        return True


def matching_text(code):
    for text in SAMPLES[code]:
        if researchnote.matches_request(text, code):
            return text
    pytest.fail(f"no research note sample matched for {code}")


def make_live(router=None, cloud=None):
    session = FakeSession()
    executor = FakeExecutor()
    command = LiveCommand(session, executor, router=router or NoParseRouter({}), cloud=cloud, log=lambda *_: None,
                          decide=lambda note: None)
    return command, executor, session


@pytest.mark.parametrize("code", ["en", "es"])
def test_a_research_note_request_runs_as_one_cloud_task_before_the_router(code):
    text = matching_text(code)
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    report = command.finish(text, code)

    assert cloud.calls == [(text, [])]
    assert session.calls == [] and executor.ran == []
    assert [item["line"] for item in report.actions] == ["press #1"]
    assert report.error == ""


@pytest.mark.parametrize("code", ["en", "es"])
def test_a_research_note_request_without_the_cloud_planner_fails_clearly(code):
    text = matching_text(code)
    command, executor, session = make_live()

    report = command.finish(text, code)

    assert report.error == researchnote.unavailable(code)
    assert executor.ran == [] and session.calls == []
    assert command.fired == {}


def test_a_research_note_request_in_a_private_front_is_not_sent_to_the_cloud():
    text = matching_text("en")
    cloud = Cloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)
    command._private_front = lambda: True

    report = command.finish(text, "en")

    assert cloud.calls == [] and executor.ran == [] and session.calls == []
    assert "non-private" in report.error


def test_a_research_note_request_keeps_the_planner_refusal():
    text = matching_text("en")
    cloud = RefusingCloud([action("press #1")])
    command, executor, session = make_live(cloud=cloud)

    report = command.finish(text, "en")

    assert report.refused and command.halted == "the user said no"
    assert executor.ran == [] and session.calls == []


def test_a_matching_partial_research_request_fires_and_drafts_nothing():
    text = matching_text("en")
    command, executor, session = make_live()
    command.drafter.max_calls = 3

    command.update(text, "en", last_conf=0.5)
    command.update(text, "en", last_conf=0.5)

    assert executor.ran == [] and session.calls == []
    assert command.fired == {} and command.prev == {} and command.drafter.calls == 0


def test_a_matching_partial_research_request_is_not_closed_early_by_the_trigger():
    text = matching_text("en")
    command, _, _ = make_live()
    trigger = WantsClose()
    command.trigger = trigger

    assert command.should_close(text, "en", 1000.0) is False
    assert trigger.asked == []
