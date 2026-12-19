"""The selector is asked about a clause the rules leave to it while the person is still speaking:
the question runs off the listening thread, so speech is never held while it is answered, and an
answer that arrives after the words, the utterance, the place or the stop changed is not kept."""
import threading
import time

import pytest

from runtime.actions import parse_line
from runtime.fast import BRAIN

from local_draft_fakes import SNAP, Selector, install_screen, make, speak


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


class GatedSelector(Selector):
    """A selector whose answer waits on a gate, so a test decides when it arrives."""

    def __init__(self, lines=("press #2",)):
        super().__init__(lines)
        self.started, self.gate = threading.Event(), threading.Event()

    def record(self, transcript, snap, history):
        super().record(transcript, snap, history)
        self.started.set()

    def answer(self):
        self.gate.wait(5)
        yield from super().answer()


class CountingSelector(Selector):
    """A selector that records how many answers ran at once, each one slow enough to overlap."""

    def __init__(self, lines=("press #2",), answer_seconds=0.1):
        super().__init__(lines)
        self.answer_seconds = answer_seconds
        self.active, self.peak = 0, 0
        self._guard = threading.Lock()

    def answer(self):
        with self._guard:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(self.answer_seconds)
            yield from super().answer()
        finally:
            with self._guard:
                self.active -= 1


def table(text):
    return {text: [(0, "other", BRAIN, None, text)]}


def speak_without_waiting(lc, text, lang="en"):
    """Two fresh decodes that agree, without waiting: the question is left in flight."""
    lc.update(text, lang, last_conf=0.5)
    lc.update(text, lang, last_conf=0.5)


def test_the_listening_thread_is_not_held_while_the_selector_answers():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    listener = threading.Thread(target=speak_without_waiting, args=(lc, text))
    listener.start()
    listener.join(2)

    assert not listener.is_alive()            # update returned while the selector was still answering
    assert selector.started.wait(2)           # the question was made, on a thread of its own

    selector.gate.set()
    assert lc.local_drafts.settle()
    lc.close()


def test_the_end_of_the_sentence_reuses_an_answer_made_while_speaking():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    speak_without_waiting(lc, text)
    assert selector.started.wait(2)           # the question is in flight, held by the gate
    selector.gate.set()
    assert lc.local_drafts.settle()           # the answer arrived and was kept before the sentence ended

    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1                          # asked once, while speaking
    assert session.planned == [(SNAP, ["press #2"])]         # reused: the selector was not asked again
    assert rep.local_drafted is True
    lc.close()


def test_the_end_of_the_sentence_does_not_wait_for_a_question_still_running():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    speak_without_waiting(lc, text)
    assert selector.started.wait(2)           # the question is in flight, held by the gate

    out = []
    started = time.perf_counter()
    finisher = threading.Thread(target=lambda: out.append(lc.finish(text, "en")))
    finisher.start()
    finisher.join(5)
    elapsed = time.perf_counter() - started

    assert elapsed < 0.45                                    # the old 0.5 s wait for the answer is gone
    assert session.calls == [(text, [])]                     # it asks the way it would without a draft
    assert out[0].local_drafted is False                     # only an answer already finished is reused
    selector.gate.set()
    assert lc.local_drafts.settle()
    lc.close()


def test_two_questions_asked_while_speaking_never_run_at_once():
    first, second = "press the second button", "click the big red one"
    both = {**table(first), **table(second)}
    selector = CountingSelector()
    lc, ex, session = make(both, selector=selector)

    speak_without_waiting(lc, first)
    speak_without_waiting(lc, second)
    assert lc.local_drafts.settle()

    assert len(selector.asked) == 2
    assert selector.peak == 1                                # the selector never ran on two threads at once
    lc.close()


def test_an_answer_left_over_by_a_reset_utterance_is_not_kept():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    speak_without_waiting(lc, text)
    assert selector.started.wait(2)

    lc.local_drafts.reset()                   # the next utterance began while the question was running
    selector.gate.set()
    assert lc.local_drafts.settle()

    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_stop_while_the_selector_answers_drops_the_answer():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    speak_without_waiting(lc, text)
    assert selector.started.wait(2)

    lc.ex.stop.set()
    selector.gate.set()
    assert lc.local_drafts.settle()
    lc.ex.stop.clear()

    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_a_place_that_became_private_drops_the_answer():
    text = "press the second button"
    selector = GatedSelector()
    lc, ex, session = make(table(text), selector=selector)

    speak_without_waiting(lc, text)
    assert selector.started.wait(2)

    lc._private_front = lambda: True
    selector.gate.set()
    assert lc.local_drafts.settle()

    rep = lc.finish(text, "en")

    assert session.planned == [] and rep.local_drafted is False
    lc.close()


def test_a_negation_while_speaking_drops_the_answer():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make(table(text), selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    lc.update("no delete that", "en")         # the speaker may still correct the command

    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1
    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()
