from datetime import datetime, timedelta, timezone

import pytest

from runtime.actions import parse_line
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.plancache import PlanCache
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, FinishedCloud, action
from tests.support.live_fakes import screen as screen
from tests.planning.test_plancache import FakeClock

TEXT = "go to my profile"
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
START_URL, END_URL = "https://github.com/", "https://github.com/octocat"
NOTES = 'open_app "Notes"'


@pytest.fixture(autouse=True)
def no_real_screen(screen):
    return screen


class Browser:
    def __init__(self, bundle_id: str):
        self.bundle_id = bundle_id

    def front(self):
        return {"name": "Safari", "bundle_id": self.bundle_id, "path": "/Applications/Safari.app"}

    def pump(self, seconds):
        return None


class SwitchingBrowser(Browser):
    """An app in front that the planner's own steps replace once it has run."""

    def __init__(self, bundle_id: str, cloud, replaced_by: str):
        super().__init__(bundle_id)
        self.cloud = cloud
        self.replaced_by = replaced_by

    def front(self):
        app = super().front()
        if self.cloud.calls:
            app["bundle_id"] = self.replaced_by
        return app


class RunningCloud(FinishedCloud):
    """A planner that carries out the lines it reports, as the cloud brain does."""

    def __init__(self, executor, actions):
        super().__init__(actions)
        self.executor = executor

    def handle(self, *arguments, **keywords):
        report = super().handle(*arguments, **keywords)

        for entry in report.actions:
            self.executor.run(parse_line(entry["line"]), None, "en")

        return report


def command(tmp_path, clock=None, bundle_id="com.apple.Safari", cloud_actions=None):
    ex = FakeExecutor()
    session = FakeSession([])
    session.reader = Browser(bundle_id)
    cloud = RunningCloud(ex, cloud_actions or [action("press #7"), action("press #12")])
    router = FakeRouter({TEXT: [(0, "other", BRAIN, None, TEXT)]})
    router.remembers = lambda text, lang: True
    plans = PlanCache(str(tmp_path / "plans.json"), clock=clock)
    lc = LiveCommand(session, ex, router=router, log=lambda *_: None, cloud=cloud, plans=plans,
                     decide=lambda note: None)
    lc._front_url = lambda: END_URL if cloud.calls else START_URL
    lc._private_front = lambda: False
    return lc, ex, session, cloud, plans


def test_a_request_asked_again_in_the_same_app_reaches_the_page_without_the_planner(tmp_path):
    lc, ex, session, cloud, plans = command(tmp_path)
    lc.finish(TEXT, "en")
    assert len(cloud.calls) == 1 and plans.items()[0].app == "com.apple.Safari"

    lc.start()
    rep = lc.finish(TEXT, "en")

    assert len(cloud.calls) == 1 and len(session.calls) == 1
    assert ex.ran[-1] == f'open_url "{END_URL}"'
    assert [entry["detail"] for entry in rep.actions] == ["remembered"]
    assert plans.items()[0].uses == 1


def test_the_same_request_in_another_app_asks_the_planner_again(tmp_path):
    lc, ex, session, cloud, _plans = command(tmp_path, cloud_actions=[action(NOTES)])
    lc.finish(TEXT, "en")

    session.reader = Browser("com.google.Chrome")
    lc.start()
    lc.finish(TEXT, "en")

    assert len(cloud.calls) == 2
    assert ex.ran.count(NOTES) == 2


def test_a_plan_belongs_to_the_app_the_request_was_asked_in_not_the_one_it_opened(tmp_path):
    lc, ex, session, cloud, plans = command(tmp_path, cloud_actions=[action(NOTES)])
    session.reader = SwitchingBrowser("com.apple.Safari", cloud, "com.apple.Notes")
    lc.finish(TEXT, "en")

    assert [plan.app for plan in plans.items()] == ["com.apple.Safari"]

    session.reader = Browser("com.apple.Safari")
    lc.start()
    lc.finish(TEXT, "en")

    assert len(cloud.calls) == 1
    assert ex.ran[-1] == NOTES


def test_an_expired_plan_asks_the_planner_again(tmp_path):
    clock = FakeClock(START)
    lc, ex, _session, cloud, _plans = command(tmp_path, clock=clock, cloud_actions=[action(NOTES)])
    lc.finish(TEXT, "en")

    clock.when = START + timedelta(days=31)
    lc.start()
    lc.finish(TEXT, "en")

    assert len(cloud.calls) == 2
    assert ex.ran.count(NOTES) == 2


def test_a_request_one_word_away_uses_the_plan_without_the_planner(tmp_path):
    near = "go to my own profile"
    lc, ex, _session, cloud, _plans = command(tmp_path, cloud_actions=[action(NOTES)])
    lc.finish(TEXT, "en")
    lc.router.table[near] = [(0, "other", BRAIN, None, near)]

    lc.start()
    rep = lc.finish(near, "en")

    assert len(cloud.calls) == 1
    assert ex.ran[-1] == NOTES
    assert [entry["detail"] for entry in rep.actions] == ["remembered"]


def test_a_request_two_words_away_asks_the_planner(tmp_path):
    far = "go to my very own profile"
    lc, ex, _session, cloud, _plans = command(tmp_path, cloud_actions=[action(NOTES)])
    lc.finish(TEXT, "en")
    lc.router.table[far] = [(0, "other", BRAIN, None, far)]

    lc.start()
    lc.finish(far, "en")

    assert len(cloud.calls) == 2
    assert ex.ran.count(NOTES) == 2
