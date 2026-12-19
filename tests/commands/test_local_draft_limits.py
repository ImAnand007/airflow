"""When the early question about a clause the rules leave to the local selector is not asked, or
its answer is not kept: a partial that is not whole, a clause seen once, a rule or a task, a
clause that can only be seen, the limits per utterance, and a setting that is off."""
import pytest

from runtime import live as live_mod
from runtime.axtree import Element
from runtime.fast import BRAIN, READY
from runtime.live import LiveCommand

from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession
from tests.support.live_board import drawn_page

from tests.support.local_draft_fakes import NOTES, SNAP, SPARSE, Selector, Trigger, arm, install_screen, make, speak


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


def test_a_partial_the_trigger_does_not_call_whole_is_not_asked_about():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector, trigger=Trigger(act=False))

    speak(lc, text)

    assert selector.asked == [] and session.calls == []
    lc.close()


def test_no_draft_in_a_private_app_or_site():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)
    lc._private_front = lambda: True       # a bank, a government site, mail: it stays on the Mac

    speak(lc, text)
    assert selector.asked == []

    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_no_draft_where_the_session_reads_the_window_pixels():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)
    lc.pre_snap = SPARSE                   # almost nothing named: the session would read its pixels

    speak(lc, text)
    assert selector.asked == []

    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_no_draft_without_a_watch_on_the_app_in_front():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)
    lc.pre_heard = (None, 0)               # nobody watches that app: no change could be noticed
    lc.pre_read = None

    speak(lc, text)
    assert selector.asked == []

    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_clause_seen_in_only_one_fresh_decode_is_not_asked_about():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    lc.update(text, "en", last_conf=0.5)

    assert selector.asked == []
    lc.close()


def test_a_clause_seen_again_in_a_repeated_decode_is_not_asked_about():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    lc.update(text, "en", last_conf=0.5)
    lc.update(text, "en", last_conf=0.5, fresh=False)

    assert selector.asked == []
    lc.close()


def test_a_rule_clause_is_not_asked_about():
    text = "open notes"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "open", READY, NOTES, text)]}, selector=selector)

    speak(lc, text)

    assert selector.asked == []
    lc.close()


def test_a_task_clause_is_not_asked_about():
    text = "copy the title and paste it in a note"
    selector = Selector(["press #2"])
    ex = FakeExecutor()
    session = FakeSession()
    session.brain = selector
    router = FakeRouter({text: [(0, "task", BRAIN, None, text)]})
    router.tasks = True
    lc = LiveCommand(session, ex, router=router, log=lambda *_: None, trigger=Trigger(), cloud=Cloud([]),
                     decide=lambda note: None)
    arm(lc)

    speak(lc, text)

    assert selector.asked == []
    lc.close()


def test_a_clause_that_can_only_be_seen_is_not_asked_about(monkeypatch):
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    text = "press the black cross"
    selector = Selector(["press #2"])
    ex = FakeExecutor()
    session = FakeSession()
    session.brain = selector
    lc = LiveCommand(session, ex, router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                     log=lambda *_: None, trigger=Trigger(), cloud=Cloud([]), decide=lambda note: None)
    page = drawn_page()
    page.add([Element(i, "AXButton", "button", f"b{i}", frame=[10.0 * i, 60.0, 30.0, 30.0]) for i in (10, 11)])
    arm(lc, page)

    speak(lc, text)

    assert selector.asked == []
    lc.close()


def test_at_most_the_configured_number_of_questions_is_asked_per_utterance(monkeypatch):
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0,
                                                     "draft": {"local": True, "local_most": 1}})
    first, second = "press the second button", "click the big red one"
    table = {first: [(0, "other", BRAIN, None, first)], second: [(0, "other", BRAIN, None, second)]}
    selector = Selector(["press #2"])
    lc, ex, session = make(table, selector=selector)

    speak(lc, first)
    speak(lc, second)

    assert len(selector.asked) == 1
    lc.close()


def test_the_same_clause_is_asked_about_only_once():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text, times=3)

    assert len(selector.asked) == 1
    lc.close()


def test_a_selector_that_answers_wait_is_not_kept():
    text = "press the second button"
    selector = Selector(wait=True)
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_line_the_session_would_not_run_is_not_kept():
    text = "make it bigger"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "none", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_with_the_local_setting_off_the_selector_is_not_asked_while_speaking(monkeypatch):
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": {"local": False}})
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)

    assert selector.asked == []
    rep = lc.finish(text, "en")
    assert session.calls == [(text, [])] and rep.local_drafted is False
    lc.close()


def first_read_given_to_the_session(monkeypatch, local, changed=True):
    """The first read the session is handed for a clause whose draft read no longer stands, with the
    local draft on or off."""
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0,
                                                     "draft": {"local": local, "local_most": 2}})
    text = "press the second button"
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=Selector(["press #2"]))
    arm(lc)
    lc.pre_read.watch.changed = changed

    lc.finish(text, "en")

    first = session.first_snaps[0]
    lc.close()
    return first


@pytest.mark.parametrize("local", [False, True])
def test_an_unverified_read_is_not_given_to_the_session(monkeypatch, local):
    assert first_read_given_to_the_session(monkeypatch, local) is None


@pytest.mark.parametrize("local", [False, True])
def test_a_watched_bound_read_is_given_to_the_session(monkeypatch, local):
    assert first_read_given_to_the_session(monkeypatch, local, changed=False) is SNAP
