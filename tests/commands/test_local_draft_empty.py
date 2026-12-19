import dataclasses
import threading
from types import SimpleNamespace

import pytest

from runtime.fast import BRAIN

from tests.support.local_draft_fakes import SNAP, WINDOW_NUMBER, Selector, arm, install_screen, make, speak


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


def table(text):
    return {text: [(0, "none", BRAIN, None, text)]}


class FailingSelector(Selector):
    def plan(self, lang, transcript, snap, history):
        self.record(transcript, snap, history)
        raise RuntimeError("selection failed")


class GatedSelector(Selector):
    def __init__(self):
        super().__init__([])
        self.started, self.gate = threading.Event(), threading.Event()

    def record(self, transcript, snap, history):
        super().record(transcript, snap, history)
        self.started.set()

    def answer(self):
        self.gate.wait(5)
        yield from super().answer()


def clean_last(confidence=0.99):
    return SimpleNamespace(skipped=False, cut=False, errors=[], confidence=confidence)


@pytest.mark.parametrize("last", [clean_last()])
def test_a_clean_empty_answer_is_reused_at_the_end_without_asking_the_selector_again(last):
    text = "press the second button"
    selector = Selector([])
    selector.last = last
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.planned == [(SNAP, [])] and session.calls == []
    assert rep.actions == [] and rep.local_drafted is False
    lc.close()


def test_an_empty_answer_is_not_reused_when_the_final_words_differ():
    partial, final = "press the second button", "press the third button"
    selector = Selector([])
    lc, ex, session = make({**table(partial), **table(final)}, selector=selector)

    speak(lc, partial)
    rep = lc.finish(final, "en")

    assert len(selector.asked) == 1
    assert session.planned == [] and session.calls == [(final, [])]
    assert rep.local_drafted is False
    lc.close()


def test_an_empty_answer_is_not_reused_when_the_final_language_differs():
    text = "press the second button"
    selector = Selector([])
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text, lang="es")
    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


@pytest.mark.parametrize("stale", ["watch", "actions", "window", "app"])
def test_an_empty_answer_is_dropped_when_the_screen_context_changed(stale):
    text = "press the second button"
    selector = Selector([])
    lc, ex, session = make(table(text), selector=selector)
    watch = arm(lc)

    speak(lc, text)
    if stale == "watch":
        watch.changed = True
    elif stale == "actions":
        lc.pre_read = dataclasses.replace(lc.pre_read, actions_before=lc.pre_read.actions_before - 1)
    elif stale == "window":
        lc.session.reader.number = WINDOW_NUMBER + 1
    else:
        lc.session.reader.app["pid"] = 2
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_an_empty_answer_is_dropped_when_the_front_became_private():
    text = "press the second button"
    selector = Selector([])
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    lc._private_front = lambda: True
    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_an_empty_answer_is_dropped_after_the_draft_generation_is_reset():
    text = "press the second button"
    selector = Selector([])
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    lc.local_drafts.reset()
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


@pytest.mark.parametrize("last", [
    None, SimpleNamespace(), clean_last(True),
    SimpleNamespace(skipped=True, cut=False, errors=[], confidence=0.99),
    clean_last(0.5),
    SimpleNamespace(skipped=False, cut=False, errors=["not an action line"], confidence=0.99),
    SimpleNamespace(skipped=False, cut=True, errors=[], confidence=0.99),
])
def test_an_uncertain_or_failed_empty_answer_is_not_kept(last):
    text = "press the second button"
    selector = Selector([])
    selector.last = last
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_an_error_while_asking_the_selector_does_not_cache_an_empty_answer():
    text = "press the second button"
    selector = FailingSelector([])
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_an_in_flight_empty_answer_is_dropped_when_the_utterance_resets():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    lc.update(text, "en", last_conf=0.5)
    lc.update(text, "en", last_conf=0.5)
    assert selector.started.wait(2)
    lc.local_drafts.reset()
    selector.gate.set()
    assert lc.local_drafts.settle()
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()
