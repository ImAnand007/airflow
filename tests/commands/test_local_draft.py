"""A clause the rules leave to the local selector, decided while the user is still speaking: the
selector is asked once on the read taken when speech began, and its answer is used only while the
words, the app, the window and the read are still the ones it was asked on."""
import dataclasses
import threading

import pytest

from runtime import axtree, localdraft
from runtime.fast import BRAIN
from runtime.live import LiveCommand

from tests.support.live_fakes import FakeExecutor, FakeRouter

from tests.support.local_draft_fakes import (SNAP, WINDOW_NUMBER, DraftSession, Expanded, Replanned, Screen, Selector, Trigger, Watch,
                               arm, install_screen, make, speak)


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    install_screen(monkeypatch)


def test_a_clause_the_selector_decides_is_asked_once_while_speaking_and_runs_at_the_end():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)

    assert selector.asked == [(text, SNAP, [])]              # asked once, on the read from speech
    assert ex.ran == [] and session.calls == []              # nothing ran and nobody was asked the usual way
    assert len(selector.threads) == 1                        # asked off the listening thread
    assert selector.threads[0] != threading.get_ident()

    rep = lc.finish(text, "en")

    assert len(selector.asked) == 1                          # the selector is not asked again at the end
    assert session.calls == []                               # the selector path of the session was not used
    assert session.planned == [(SNAP, ["press #2"])]         # the drafted lines were handed as the first plan
    assert [a["line"] for a in rep.actions] == ["press #2"]
    assert rep.local_drafted is True
    lc.close()


def test_the_early_question_is_made_off_the_thread_that_called_update():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    worker = threading.Thread(target=lambda: speak(lc, text))
    worker.start()
    worker.join(5)

    assert selector.threads and worker.ident not in selector.threads
    lc.close()


def test_a_final_text_that_differs_by_one_word_drops_the_draft_and_asks_again():
    partial, final = "press the second button", "press the third button"
    table = {partial: [(0, "other", BRAIN, None, partial)], final: [(0, "other", BRAIN, None, final)]}
    selector = Selector(["press #2"])
    lc, ex, session = make(table, selector=selector)

    speak(lc, partial)
    assert len(selector.asked) == 1

    rep = lc.finish(final, "en")

    assert session.calls == [(final, [])] and session.planned == []      # the selector is asked at the end, as today
    assert rep.local_drafted is False
    lc.close()


def test_a_draft_is_not_used_when_the_words_changed_only_in_case():
    partial, final = "press the Second button", "press the second button"
    table = {partial: [(0, "other", BRAIN, None, partial)], final: [(0, "other", BRAIN, None, final)]}
    selector = Selector(["press #2"])
    lc, ex, session = make(table, selector=selector)

    speak(lc, partial)
    assert len(selector.asked) == 1

    rep = lc.finish(final, "en")

    assert session.calls == [(final, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_draft_is_not_used_when_the_language_changed():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text, lang="es")
    assert len(selector.asked) == 1

    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_confident_partial_while_speaking_uses_the_draft_without_asking_again():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)                                   # two unsure decodes: the draft is made
    assert len(selector.asked) == 1

    lc.update(text, "en", last_conf=0.9)              # the last word is sure: the brain runs during speech

    assert len(selector.asked) == 1                   # the kept answer was used: the selector is not asked again
    assert session.planned == [(SNAP, ["press #2"])]  # only what the confident partial would have run
    assert session.calls == []
    lc.close()


@pytest.mark.parametrize("changed, action_of_ours", [(True, False), (False, True)])
def test_a_screen_that_moved_between_the_draft_and_the_end_drops_it(changed, action_of_ours):
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)
    watch = arm(lc)

    speak(lc, text)
    assert len(selector.asked) == 1

    watch.changed = changed
    if action_of_ours:
        lc.pre_read = dataclasses.replace(lc.pre_read, actions_before=lc.pre_read.actions_before - 1)
    rep = lc.finish(text, "en")

    assert session.calls == [(text, [])] and session.planned == []
    assert rep.local_drafted is False
    lc.close()


def test_a_draft_is_dropped_when_its_watch_is_no_longer_alive():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    lc.pre_read.watch.alive = False
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_a_draft_is_dropped_when_another_app_came_to_the_front():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    lc.session.reader.app["pid"] = 2                  # a second process is in front now
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def test_a_draft_is_dropped_when_another_window_of_the_app_has_the_focus():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    lc.session.reader.number = WINDOW_NUMBER + 1      # the same app, another window
    rep = lc.finish(text, "en")

    assert session.planned == [] and session.calls == [(text, [])]
    assert rep.local_drafted is False
    lc.close()


def manual(text):
    """A command on a small window whose speech_started a test drives itself: the fixture's arm()
    builds the read in one step, and these tests need to see it being built."""
    selector = Selector(["press #2"])
    selector.prime = lambda snap: None
    session = DraftSession()
    session.brain = selector
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                     log=lambda *_: None, trigger=Trigger(), decide=lambda note: None)
    session.reader = Screen()
    return lc, selector


def test_a_draft_is_not_kept_when_the_watch_follows_another_app():
    text = "press the second button"
    lc, selector = manual(text)
    lc.session._listen = lambda snap, front=False: (Watch(pid=2), 1)      # another app is watched

    lc.speech_started()

    assert lc.pre_read.watch is None                                     # its silence says nothing here
    lc.close()


def test_a_draft_is_not_kept_when_the_focus_moved_while_the_screen_was_read(monkeypatch):
    text = "press the second button"
    lc, selector = manual(text)
    screen = lc.session.reader
    lc.session._listen = lambda snap, front=False: (Watch(pid=1), 1)
    reads = []

    def capture(*args, **kwargs):
        reads.append(1)
        screen.number = WINDOW_NUMBER + len(reads)                       # another window comes to the front mid-read
        return SNAP

    monkeypatch.setattr(axtree, "capture", capture)

    lc.speech_started()

    assert lc.pre_read.window is None and lc.pre_read.window_number is None
    lc.close()


def test_a_kept_draft_is_dropped_when_its_watch_now_follows_another_app():
    text = "press the second button"
    lc, selector = manual(text)
    watch = Watch(pid=2)
    lc.pre_snap = SNAP
    lc.pre_heard = ((watch, 1), axtree.actions_count())
    lc.pre_read = localdraft.PreRead(watch, 1, axtree.actions_count(), 1, "Notes", WINDOW_NUMBER)

    speak(lc, text)

    assert selector.asked == []                                          # the watch is not the read's app
    lc.close()


def test_a_watch_that_never_reported_a_notification_proves_nothing():
    text = "press the second button"
    lc, selector = manual(text)
    watch = Watch()
    lc.pre_snap = SNAP
    lc.pre_heard = ((watch, 0), axtree.actions_count())
    lc.pre_read = localdraft.PreRead(watch, 0, axtree.actions_count(), 1, "Notes", WINDOW_NUMBER)

    speak(lc, text)

    assert selector.asked == []                                          # its silence says nothing
    lc.close()


def test_a_changed_read_is_not_handed_to_the_session_when_the_draft_is_dropped():
    text = "press the second button"
    selector = Selector(["press #2"])
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    assert len(selector.asked) == 1

    lc.pre_read.watch.changed = True
    lc.finish(text, "en")

    assert session.planned == [] and session.first_snaps and all(snap is None for snap in session.first_snaps)
    lc.close()


def test_a_changed_read_is_not_handed_to_the_session_when_no_draft_was_kept():
    text = "press the second button"
    selector = Selector(wait=True)                    # its answer is not kept: there is no draft
    lc, ex, session = make({text: [(0, "other", BRAIN, None, text)]}, selector=selector)

    speak(lc, text)
    lc.pre_read.watch.changed = True
    lc.finish(text, "en")

    assert session.planned == [] and session.first_snaps and all(snap is None for snap in session.first_snaps)
    lc.close()


def test_local_drafted_is_false_when_the_first_drafted_line_failed_and_the_clause_was_planned_again():
    text = "press the second button"
    selector = Selector(["press #2"])
    session = Replanned()
    session.brain = selector
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                     log=lambda *_: None, trigger=Trigger(), decide=lambda note: None)
    arm(lc)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert session.planned == [(SNAP, ["press #2"])]
    assert rep.local_drafted is False
    lc.close()


def test_local_drafted_is_false_when_the_plan_ran_the_same_line_again_after_the_draft_failed():
    text = "press the second button"
    selector = Selector(["press #2"])
    session = Replanned(then="press #2")               # the same line, run by a fresh plan after the draft's failed
    session.brain = selector
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                     log=lambda *_: None, trigger=Trigger(), decide=lambda note: None)
    arm(lc)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert session.planned == [(SNAP, ["press #2"])]
    assert rep.local_drafted is False                  # the draft's own line failed
    lc.close()


def test_local_drafted_is_true_when_the_session_expanded_the_drafted_type_line():
    text = "type hello"
    selector = Selector(['type #7 "hello"'])
    session = Expanded('type #7 "hello world"')        # the session typed more than the selector's text
    session.brain = selector
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter({text: [(0, "other", BRAIN, None, text)]}),
                     log=lambda *_: None, trigger=Trigger(), decide=lambda note: None)
    arm(lc)

    speak(lc, text)
    rep = lc.finish(text, "en")

    assert session.planned == [(SNAP, ['type #7 "hello"'])]
    assert rep.local_drafted is True                   # the drafted line ran, with more text
    lc.close()


def test_the_host_protocol_types_the_collaborators_a_draft_calls():
    annotations = localdraft.Host.__annotations__

    assert annotations["router"] == "Router"            # the rules' parser, asked whether a clause is a task
    assert annotations["trigger"] == "Trigger | None"   # the completeness classifier, asked whether a clause is whole
    assert annotations["ex"] == "Executor"              # what runs a line, asked whether it is a dry run
