import pytest

from runtime.axtree import Snapshot
from runtime.executor import DONE
from runtime.fast import BRAIN, READY, Router, Step
from runtime.live import LiveCommand
from runtime.plancache import PlanCache
from tests.support.live_fakes import Cloud, FakeExecutor, FakeSession, action


class FakeRouter:
    _memory = None

    def __init__(self, table, tasks=False):
        self.table, self.tasks = table, tasks

    def parse(self, text, lang, final=False, quiet_ms=0.0, site=None):
        entry = self.table.get(text, [])
        return list(entry(final) if callable(entry) else entry)

    def language(self, text, code):
        return code

    def is_task(self, steps, text, code):
        return self.tasks

    def task_like(self, text, code):
        return False

    def remembers(self, text, code):
        return False


class RecordingBrain:
    def __init__(self):
        self.calls = []

    def plan(self, lang, text, snap, *args, **kwargs):
        self.calls.append(text)
        return iter(())


class DraftingLive(LiveCommand):
    def _draft_settings(self):
        return {"enabled": False, "sight": True, "quiet_ms": 0, "max_calls": 3}

    def _only_by_sight(self, step, snap):
        return True


def rules():
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)


def public_live(table, local_actions=(), cloud_actions=(), seen_actions=(), plans=None, tasks=False,
                router=None, live_class=LiveCommand):
    local = FakeSession(local_actions)
    local.seen_actions = list(seen_actions)
    cloud = Cloud(cloud_actions)
    ex = FakeExecutor()
    lc = live_class(local, ex, router=router or FakeRouter(table, tasks=tasks), log=lambda *_: None,
                    cloud=cloud, plans=plans, decide=lambda note: None)
    lc._front_url = lambda: "https://www.youtube.com/"
    return lc, ex, local, cloud


def test_a_private_search_or_play_intent_carries_the_private_destination_bit():
    requests = ("search for bank statements on Gmail", "play bank statements on Gmail")
    for text in requests:
        step, = rules().parse(text, "en", final=True)
        assert (step.status, step.line, step.is_private) == (BRAIN, None, True), text
    profile, = rules().parse("buscame el perfil de Messi en WhatsApp", "es", final=True)
    assert (profile.status, profile.line, profile.is_private) == (BRAIN, None, True)
    front, = rules().parse("search for bank statements", "en", final=True, site="https://mail.google.com/mail/u/0/")
    assert (front.status, front.line, front.is_private) == (BRAIN, None, True)


def test_explicit_public_searches_keep_their_fast_route():
    youtube, = rules().parse("search for Spinetta on YouTube", "en", final=True)
    assert (youtube.status, youtube.line, youtube.is_private) == (
        READY, 'open_url "https://www.youtube.com/results?search_query=Spinetta"', False)
    flights, = rules().parse("search for flights to Bariloche", "en", final=True)
    assert (flights.status, flights.line, flights.is_private) == (
        READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"', False)


@pytest.mark.parametrize("text", ["search for bank statements on Gmail", "play bank statements on Gmail"])
def test_a_private_intent_is_never_escalated_to_the_cloud_planner(text):
    lc, ex, local, cloud = public_live({}, seen_actions=[action("press #5")], router=rules())
    events = []
    lc.on_event = lambda kind, data: events.append((kind, data))

    lc.finish(text, "en")

    assert lc.private_in_front() is False
    assert cloud.calls == [] and local.calls == [(text, [])]
    assert any(kind == "error" and "private" in data.get("message", "") for kind, data in events)
    lc.close()


def test_a_private_intent_is_not_combined_into_a_task_step():
    text = "search for bank statements on Gmail"
    table = {text: [Step(0, "search", BRAIN, None, text, is_private=True)]}
    lc, ex, local, cloud = public_live(table, seen_actions=[action("press #5")], tasks=True)

    lc.finish(text, "en")

    assert cloud.calls == []
    lc.close()


def test_a_private_intent_is_not_replayed_from_memory_even_from_a_public_front(tmp_path):
    text = "search for bank statements on Gmail"
    plans = PlanCache(path=str(tmp_path / "plans.json"))
    plans.learn(text, "youtube.com", "en",
                [{"line": 'open_url "https://mail.google.com/mail/u/0/"', "status": DONE},
                 {"line": "key cmd+t", "status": DONE}],
                "https://www.youtube.com/", "https://www.youtube.com/")
    table = {text: [Step(0, "search", BRAIN, None, text, is_private=True)]}
    lc, ex, local, cloud = public_live(table, local_actions=[action("press #5")], plans=plans)

    rep = lc.finish(text, "en")

    assert ex.ran == [] and plans.items()[0].uses == 0
    assert all(entry["detail"] != "remembered" for entry in rep.actions)
    lc.close()


def test_no_draft_plan_is_asked_for_a_private_intent():
    text = "search for bank statements on Gmail"

    def steps(final):
        return [Step(0, "search", BRAIN if final else "wait", None, text, is_private=True)]

    lc, ex, local, cloud = public_live({text: steps}, live_class=DraftingLive)
    cloud.brain = RecordingBrain()
    lc.pre_snap = Snapshot(app={"bundle_id": "com.apple.Notes"}, window="Notes", elements=[])

    lc.update(text, "en", quiet_ms=500)

    assert lc.private_in_front() is False
    assert lc.drafter.calls == 0 and cloud.calls == [] and cloud.brain.calls == []
    lc.close()
