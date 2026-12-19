import dataclasses
import threading

import pytest

from runtime.fast import BRAIN
from runtime.live import LiveCommand

from tests.support.live_fakes import FakeExecutor, FakeRouter

from tests.support.local_draft_fakes import SNAP, DraftSession, Selector, Trigger, arm, install_screen


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


class SignallingCommand(LiveCommand):
    def __init__(self, *args, **kwargs):
        self.request_entered = threading.Event()
        super().__init__(*args, **kwargs)

    def _ask_selector(self, step, lang: str, generation: int) -> list:
        self.request_entered.set()
        return super()._ask_selector(step, lang, generation)


def make_signalling(text, selector):
    selector.prime = lambda snap: None
    session = DraftSession()
    session.brain = selector
    lc = SignallingCommand(session, FakeExecutor(), router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                           log=lambda *_: None, trigger=Trigger(), decide=lambda note: None)
    arm(lc)
    return lc, session


def queue_while_selector_is_locked(lc, text):
    for _ in range(2):
        lc.update(text, "en", last_conf=0.5)
    assert lc.request_entered.wait(2)


def test_a_queued_draft_is_dropped_when_a_new_context_replaces_the_snapshot():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, _ = make_signalling(text, selector)
    try:
        with lc._selector_lock:
            queue_while_selector_is_locked(lc, text)
            lc.start()
            lc.pre_snap = dataclasses.replace(SNAP, window="Other")

        assert lc.local_drafts.settle(2)
        assert selector.asked == []
    finally:
        lc.close()


def test_a_queued_draft_is_dropped_when_its_generation_is_reset_while_waiting():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, _ = make_signalling(text, selector)
    try:
        with lc._selector_lock:
            queue_while_selector_is_locked(lc, text)
            lc.local_drafts.reset()

        assert lc.local_drafts.settle(2)
        assert selector.asked == []
    finally:
        lc.close()


def test_cancel_while_a_draft_waits_for_the_selector_lock_drops_it_without_deadlock():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, _ = make_signalling(text, selector)
    try:
        with lc._selector_lock:
            queue_while_selector_is_locked(lc, text)
            cancelled = threading.Event()
            worker = threading.Thread(target=lambda: (lc.cancel(), cancelled.set()), daemon=True)
            worker.start()
            assert cancelled.wait(2)
            worker.join(2)

        assert lc.local_drafts.settle(2)
        assert selector.asked == []
    finally:
        lc.close()


def test_close_while_a_draft_waits_for_the_selector_lock_drops_it_without_blocking():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, _ = make_signalling(text, selector)
    try:
        with lc._selector_lock:
            queue_while_selector_is_locked(lc, text)
            closed = threading.Event()
            worker = threading.Thread(target=lambda: (lc.close(), closed.set()), daemon=True)
            worker.start()
            assert closed.wait(2)
            worker.join(2)

        assert lc.local_drafts.settle(2)
        assert selector.asked == []
    finally:
        lc.close()


def test_a_current_draft_waiting_for_the_selector_lock_answers_on_its_own_snapshot():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, session = make_signalling(text, selector)
    try:
        with lc._selector_lock:
            queue_while_selector_is_locked(lc, text)

        assert lc.local_drafts.settle(2)
        assert selector.asked == [(text, SNAP, [])]
        rep = lc.finish(text, "en")

        assert len(selector.asked) == 1
        assert session.planned == [(SNAP, ["press #2"])]
        assert rep.local_drafted is True
    finally:
        lc.close()
