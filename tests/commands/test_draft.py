import threading
from dataclasses import replace

import pytest

from runtime import live as live_mod
from runtime import session as S
from runtime.actions import parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.draft import Drafter, key
from runtime.fast import BRAIN
from runtime.executor import DONE, REFUSED, Result
from runtime.planner import BrainError, Call
from runtime.safety import StopFlag
from runtime.session import Session
from tests.support.waiting import wait_until
from tests.support.live_board import arm_pre_read, prepare_board
from tests.support.vision_pixels import Pixels
from tests.commands.test_session import Brain, Reader

NOTES_APP = {"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1}
NOTES_WINDOW = "notes-window"
NOTES_WINDOW_NUMBER = 7
SNAP = Snapshot(app=dict(NOTES_APP), window="Notes", binding=Binding(NOTES_WINDOW))
NOTES = parse_line('open_app "Notes"')
MAPS = parse_line('open_app "Maps"')


class NotesAccessibility:
    def app_element(self, pid: int) -> object:
        return ("app", pid)

    def attr_raw(self, handle: object, name: str) -> object:
        if name in ("AXFocusedWindow", "AXMainWindow"):
            return NOTES_WINDOW
        return None

    def attr(self, handle: object, name: str) -> object:
        if handle == NOTES_WINDOW and name == "AXWindowNumber":
            return NOTES_WINDOW_NUMBER
        return None


class NotesReader:
    ax = NotesAccessibility()

    def front(self) -> dict:
        return dict(NOTES_APP)

    def pump(self, seconds: float) -> None:
        pass


class RecordingExecutor:
    """Keeps the lines it was asked to run, without touching a Mac."""

    dry_run = False

    def __init__(self) -> None:
        self.stop, self.ran = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())


class DraftBrain(Brain):
    cloud = True

    def __init__(self) -> None:
        super().__init__([])
        self.last = Call(provider="draft", model="draft", ms_first_line=111.0, cost_usd=0.02)


def planned_session(monkeypatch, brain=None, executor=None):
    snap = Snapshot(app=dict(NOTES_APP), window="Notes", binding=Binding(NOTES_WINDOW), elements=[])
    monkeypatch.setattr(S.axtree, "capture", lambda *a, **k: snap)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    monkeypatch.setattr(S, "watches", lambda: None)
    brain, executor = brain or Brain([]), executor or RecordingExecutor()
    return Session(brain, executor, Reader(), log=lambda *_: None), brain, executor, snap


def test_a_draft_yields_the_lines_that_arrive_and_waits_for_the_rest():
    gate = threading.Event()

    def plan():
        yield NOTES
        gate.wait(2)
        yield MAPS

    drafter = Drafter()
    assert drafter.ask("copy the title", "en", SNAP, plan)
    draft = drafter.take("copy the title")
    got = []
    reader = threading.Thread(target=lambda: got.extend(draft.lines()))
    reader.start()

    assert wait_until(lambda: got == [NOTES])
    assert reader.is_alive()                       # the plan has not finished: the reader waits for it

    gate.set()
    reader.join(2)
    assert got == [NOTES, MAPS] and draft.is_done


def test_text_is_compared_folded_without_punctuation_or_repeated_spaces():
    assert key("Abrí  Notas.") == key("abri notas")
    assert key(" abri\tnotas ") == key("abri notas")
    assert key("abri notas") != key("abri notas y")


def test_the_draft_is_taken_only_for_the_same_text():
    finished = threading.Event()

    def plan():
        yield NOTES
        finished.set()

    drafter = Drafter()
    drafter.ask("Abrí  Notas.", "es", SNAP, plan)
    assert wait_until(finished.is_set)

    assert drafter.take("abri notas y") is None
    assert drafter.take("abri notas") is not None


def test_the_same_text_is_not_asked_twice():
    gate = threading.Event()
    calls = []

    def plan():
        calls.append(1)
        yield NOTES
        gate.wait(2)

    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, plan)
    assert not drafter.ask("Open  notes.", "en", SNAP, plan)
    assert calls == [1] and drafter.calls == 1

    gate.set()


def test_a_call_for_other_words_abandons_the_old_draft_and_closes_its_generator():
    gate, closed = threading.Event(), threading.Event()

    def first_plan():
        try:
            yield NOTES
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    drafter.ask("open notes and", "en", SNAP, first_plan)
    old = drafter.take("open notes and")
    assert next(old.lines()) is NOTES

    assert drafter.ask("open maps and", "en", SNAP, lambda: iter([MAPS]))
    gate.set()

    assert closed.wait(2) and old.is_abandoned
    assert drafter.take("open notes and") is None


def test_a_plan_that_fails_is_not_usable():
    def plan():
        raise BrainError("no key")
        yield

    drafter = Drafter()
    drafter.ask("open notes", "en", SNAP, plan)
    assert wait_until(lambda: drafter.current.is_done)

    assert drafter.take("open notes") is None


def test_a_plan_that_comes_back_empty_is_not_usable():
    drafter = Drafter()
    drafter.ask("open notes", "en", SNAP, lambda: iter(()))
    assert wait_until(lambda: drafter.current.is_done)

    assert drafter.take("open notes") is None


def test_drop_abandons_a_draft_that_was_already_taken():
    gate, closed = threading.Event(), threading.Event()

    def plan():
        try:
            yield NOTES
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    drafter.ask("open notes and", "en", SNAP, plan)
    draft = drafter.take("open notes and")
    assert next(draft.lines()) is NOTES

    drafter.drop()
    gate.set()

    assert closed.wait(2) and draft.is_abandoned
    assert drafter.calls == 0

def test_a_first_plan_runs_without_asking_on_the_snapshot_it_was_planned_for(monkeypatch):
    s, brain, executor, snap = planned_session(monkeypatch)

    rep = s.handle("open notes", "en", first_snap=snap, first_plan=parse('open_app "Notes"\ndone'))

    assert brain.calls == [] and rep.finished
    assert executor.ran == ['open_app "Notes"']


def test_a_first_plan_requires_the_snapshot_it_was_planned_for(monkeypatch):
    s, _, _, _ = planned_session(monkeypatch)

    with pytest.raises(ValueError):
        s.handle("open notes", "en", first_plan=parse('open_app "Notes"\ndone'))


def test_a_first_plan_is_dropped_when_the_read_it_was_planned_on_is_replaced(monkeypatch):
    bad = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}, window="Notes",
                   elements=[], stats={"window": {"error": "cannot complete"}})
    good = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}, window="Notes",
                    elements=[Element(i, "AXButton", "button", f"b{i}") for i in range(1, 7)])
    monkeypatch.setattr(S.axtree, "capture", lambda *a, **k: good)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    monkeypatch.setattr(S, "watches", lambda: None)
    executor = RecordingExecutor()
    brain = Brain(['press #5'])
    s = Session(brain, executor, Reader(), log=lambda *_: None)

    s.handle("press the second button", "en", first_snap=bad, first_plan=parse('press #1\ndone'))

    assert brain.calls                     # the session asked instead of running a plan for the replaced read
    assert 'press #1' not in executor.ran  # the stale line was never run


def test_the_cost_of_the_round_that_used_the_draft_is_reported(monkeypatch):
    s, brain, _, snap = planned_session(monkeypatch, brain=DraftBrain())

    rep = s.handle("open notes", "en", first_snap=snap, first_plan=parse('open_app "Notes"\ndone'))

    assert rep.brain_calls[0]["provider"] == "draft"
    assert rep.cloud_calls == 1 and rep.cost_usd == 0.02


def test_a_stop_while_a_first_plan_is_still_streaming_keeps_the_rest_from_running(monkeypatch):
    s, brain, executor, snap = planned_session(monkeypatch)
    gate, first = threading.Event(), threading.Event()

    def plan():
        yield NOTES
        first.set()
        gate.wait(2)
        yield MAPS

    out = []
    worker = threading.Thread(target=lambda: out.append(
        s.handle("open notes and maps", "en", first_snap=snap, first_plan=plan())))
    worker.start()
    assert first.wait(2) and wait_until(lambda: executor.ran == ['open_app "Notes"'])

    s.ex.stop.set()
    gate.set()
    worker.join(2)

    assert executor.ran == ['open_app "Notes"'] and out[0].stopped


def test_a_line_of_the_first_plan_that_the_gate_refuses_is_refused(monkeypatch):
    class Refusing(RecordingExecutor):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result(REFUSED if action.line() == 'open_app "Maps"' else DONE, action.line())

    s, brain, executor, snap = planned_session(monkeypatch, executor=Refusing())

    rep = s.handle("open notes and maps", "en", first_snap=snap,
                   first_plan=parse('open_app "Notes"\nopen_app "Maps"\ndone'))

    assert executor.ran == ['open_app "Notes"', 'open_app "Maps"'] and rep.refused
    assert rep.actions[-1]["status"] == REFUSED and not rep.stopped


TEXT = "copy the title and paste it in a new note"


class ScriptedBrain:
    """A planner whose plan is given, and which can fail instead of answering."""

    cloud = True
    sees_content = True

    def __init__(self, lines=(), error=None):
        self.lines, self.error = list(lines), error
        self.calls, self.last = [], Call(provider="fake", model="fake")

    def plan(self, lang, transcript, snap, history, notes=None):
        self.calls.append(transcript)
        self.last = Call(provider="fake", model="fake", ms_first_line=10.0)
        if self.error is not None:
            raise self.error
        for line in self.lines:
            yield parse_line(line)


def planned_live(monkeypatch, brain=None, table=None, settings=None, **executor_options):
    from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession
    from runtime.live import LiveCommand

    text = TEXT
    table = table or {text: [(0, "task", BRAIN, None, text)]}
    router = FakeRouter(table)
    router.tasks = True
    router.task_like = lambda *a: True
    ex, local, cloud = FakeExecutor(**executor_options), FakeSession([]), Cloud([])
    cloud.brain = brain or ScriptedBrain()
    notes = []
    lc = LiveCommand(local, ex, router=router, log=lambda *_: None, cloud=cloud, decide=notes.append)
    arm_pre_read(lc, SNAP, NotesReader(), Unchanged())
    draft = {"enabled": True, "quiet_ms": 120, "max_calls": 3}
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0, "draft": draft, **(settings or {})})
    return lc, ex, local, cloud, notes


def speak(lc, text=TEXT, times=2, quiet_ms=0.0):
    for _ in range(times):
        lc.update(text, "en", quiet_ms=quiet_ms)


def test_no_action_runs_before_the_end_of_speech_while_a_draft_is_made(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, ex, local, cloud, _ = planned_live(monkeypatch, brain)

    speak(lc)

    assert wait_until(lambda: len(brain.calls) == 1)
    assert ex.ran == [] and local.calls == []


def test_a_plan_made_while_speaking_is_used_at_the_end_with_one_planner_call(monkeypatch):
    lines = ['open_url "https://example.com"', "press #1"]
    brain = ScriptedBrain(lines)
    lc, ex, local, cloud, notes = planned_live(monkeypatch, brain)

    speak(lc)
    assert wait_until(lambda: len(brain.calls) == 1)
    rep = lc.finish(TEXT, "en")

    assert len(brain.calls) == 1 and cloud.calls == [] and cloud.planned == [(SNAP, lines)]
    assert [a["line"] for a in rep.actions] == lines
    assert ex.ran == [] and lc.draft_used and lc.draft_calls == 1
    assert notes[-1]["draft"] is True and notes[-1]["draft_calls"] == 1


class Watch:
    changed = False
    pid = NOTES_APP["pid"]
    alive = True

    def changed_since(self, mark):
        return self.changed

    def has_reported(self, mark):
        return self.alive and mark > 0


class Changed(Watch):
    changed = True


class Unchanged(Watch):
    pass


@pytest.mark.parametrize("watch, actions_since", [(Changed(), 0), (Unchanged(), 1)])
def test_a_plan_made_while_speaking_is_not_used_when_the_screen_it_read_may_have_changed(monkeypatch, watch,
                                                                                       actions_since):
    from runtime import axtree
    brain = ScriptedBrain(['open_url "https://example.com"', "press #1"])
    lc, ex, local, cloud, _ = planned_live(monkeypatch, brain)

    speak(lc)
    assert wait_until(lambda: len(brain.calls) == 1 and lc.drafter.current is not None
                      and lc.drafter.current.is_done)
    draft = lc.drafter.current
    assert draft is not None and draft.is_usable()

    lc.pre_read = replace(lc.pre_read, watch=watch, actions_before=axtree.actions_count() - actions_since)
    lc.pre_heard = ((watch, lc.pre_read.mark), lc.pre_read.actions_before)
    lc.finish(TEXT, "en")

    assert cloud.planned == [] and cloud.calls == [(TEXT, [])]
    assert lc.draft_used is False and lc.draft_calls == 1


def test_a_plan_made_while_speaking_is_used_when_the_app_reported_no_change_since_its_read(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"', "press #1"])
    lc, ex, local, cloud, _ = planned_live(monkeypatch, brain)
    lc.pre_read = replace(lc.pre_read, watch=Unchanged())
    lc.pre_heard = ((lc.pre_read.watch, lc.pre_read.mark), lc.pre_read.actions_before)

    speak(lc)
    assert wait_until(lambda: len(brain.calls) == 1)
    lc.finish(TEXT, "en")

    assert cloud.calls == [] and lc.draft_used


def test_the_mark_of_the_app_is_taken_before_the_read_at_the_start_of_speech(monkeypatch):
    from runtime import axtree
    lc, _, local, _, _ = planned_live(monkeypatch)
    order, watch = [], Unchanged()
    local._listen = lambda snap, front=False: order.append("mark") or (watch, 7)
    local.brain = type("Priming", (), {"prime": lambda self, snap: None})()
    monkeypatch.setattr(axtree, "capture", lambda *a, **k: order.append("read") or SNAP)

    lc.speech_started()

    assert order[:2] == ["mark", "read"] and lc.pre_heard == ((watch, 7), axtree.actions_count())


@pytest.mark.parametrize("final", ["copy the title and paste it in a new note and press send", "copy"])
def test_a_final_text_with_one_word_more_or_less_asks_again(monkeypatch, final):
    partial = TEXT
    table = {partial: [(0, "task", BRAIN, None, partial)], final: [(0, "task", BRAIN, None, final)]}
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, ex, local, cloud, notes = planned_live(monkeypatch, brain, table=table)

    speak(lc, text=partial)
    assert wait_until(lambda: len(brain.calls) == 1)
    lc.finish(final, "en")

    assert cloud.calls == [(final, [])] and cloud.planned == []
    assert lc.draft_used is False and lc.draft_calls == 1
    assert notes[-1]["draft"] is False and notes[-1]["draft_calls"] == 1


def test_no_draft_is_made_when_the_front_is_private(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain)
    lc._private_front = lambda: True

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_in_a_dry_run(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain, dry_run=True)

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_without_a_cloud_session(monkeypatch):
    from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
    from runtime.live import LiveCommand

    table = {TEXT: [(0, "none", BRAIN, None, TEXT)]}
    router = FakeRouter(table)
    router.task_like = lambda *a: True
    local, ex = FakeSession([]), FakeExecutor()
    lc = LiveCommand(local, ex, router=router, log=lambda *_: None, decide=lambda note: None)
    lc.pre_snap = SNAP
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85,
                                                     "scroll_search_pages": 0,
                                                     "draft": {"enabled": True, "quiet_ms": 120, "max_calls": 3}})

    speak(lc)

    assert lc.drafter.calls == 0 and local.calls == []


def test_no_draft_is_made_with_the_setting_off(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain, settings={"draft": {"enabled": False}})

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_after_a_fast_action_of_the_same_utterance(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain)
    lc.submitted = 1

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_for_a_request_that_is_not_a_task(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain)
    lc.router.tasks = False

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_when_stopped(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, ex, _, _, _ = planned_live(monkeypatch, brain)
    ex.stop.set()

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_no_draft_is_made_when_the_conversation_setting_is_on(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain, settings={"planner_conversation": True})

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


@pytest.mark.parametrize("brain", [ScriptedBrain(error=BrainError("no key")), ScriptedBrain()])
def test_a_failed_or_empty_draft_falls_back_to_one_normal_call(monkeypatch, brain):
    lc, _, _, cloud, _ = planned_live(monkeypatch, brain)

    speak(lc)
    assert wait_until(lambda: lc.drafter.current.is_done)
    lc.finish(TEXT, "en")

    assert cloud.calls == [(TEXT, [])] and cloud.planned == [] and lc.draft_used is False


def test_no_more_than_the_configured_number_of_draft_calls_is_made(monkeypatch):
    first, second = "copy the title", "copy the title and"
    table = {first: [(0, "task", BRAIN, None, first)], second: [(0, "task", BRAIN, None, second)]}
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain, table=table,
                                  settings={"draft": {"enabled": True, "quiet_ms": 120, "max_calls": 1}})

    speak(lc, text=first)
    speak(lc, text=second)

    assert brain.calls == [first] and lc.drafter.calls == 1


def test_a_reader_waiting_for_more_lines_ends_when_the_draft_is_abandoned():
    gate, closed = threading.Event(), threading.Event()

    def plan():
        try:
            yield NOTES
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    drafter.ask("open notes and", "en", SNAP, plan)
    draft = drafter.take("open notes and")
    got = []
    reader = threading.Thread(target=lambda: got.extend(draft.lines()))
    reader.start()
    assert wait_until(lambda: got == [NOTES]) and reader.is_alive()

    drafter.drop()
    reader.join(2)

    assert not reader.is_alive() and got == [NOTES]
    gate.set()
    assert closed.wait(2)


def test_no_draft_is_made_for_a_request_that_asks_to_be_shown_something(monkeypatch):
    brain = ScriptedBrain(['open_url "https://example.com"'])
    lc, _, _, _, _ = planned_live(monkeypatch, brain)
    lc.router.point_shape = lambda *a: "circle"

    speak(lc)

    assert brain.calls == [] and lc.drafter.calls == 0


def test_a_plan_that_fails_after_a_line_tells_its_reader_why():
    gate = threading.Event()

    def plan():
        yield NOTES
        gate.wait(2)
        raise BrainError("the connection went away")

    drafter = Drafter()
    drafter.ask("open notes", "en", SNAP, plan)
    lines = drafter.take("open notes").lines()

    assert next(lines) is NOTES
    gate.set()
    with pytest.raises(BrainError):
        next(lines)


class SeeingBrain(ScriptedBrain):
    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.seen = {"picture": picture, "system": system, "elements": [e.id for e in snap.elements]}
        yield from super().plan(lang, transcript, snap, history, notes)


def test_words_that_can_only_be_worked_on_by_sight_are_drafted_with_the_picture_taken_when_speech_began(
    monkeypatch, request,
):
    from runtime import look

    lc, brain, said, _ = drafted_by_sight(monkeypatch)
    prepare_board(lc, request)
    picture = lc.pre_sight[0].result(timeout=2)
    assert picture is not None and (picture.width, picture.height) == (1200, 700)

    speak(lc, said)

    assert wait_until(lambda: brain.calls == [said])
    assert brain.seen["picture"] == picture.data_url and brain.seen["system"] == look.sight_prompt()
    assert brain.seen["elements"] == [1] and lc.ex.ran == []


def drafted_by_sight(monkeypatch, settings=None):
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    said = "press the black cross"
    brain = SeeingBrain(["press #1 300 200", "done"])
    draft = {"enabled": False, "sight": True, "quiet_ms": 120, "max_calls": 3, **(settings or {})}
    lc, _, _, _, _ = planned_live(monkeypatch, brain, table={said: [(0, "other", BRAIN, None, said)]},
                                  settings={"draft": draft})
    lc.router.tasks = False
    looked = []
    lc.on_event = lambda kind, data: looked.append((data, list(brain.calls))) if kind == "looked" else None
    return lc, brain, said, looked


def test_a_draft_by_sight_tells_the_client_before_its_picture_is_sent(monkeypatch, request):
    lc, brain, said, looked = drafted_by_sight(monkeypatch)
    prepare_board(lc, request)

    speak(lc, said)

    assert wait_until(lambda: brain.calls == [said])
    assert looked == [({"app": "Chrome", "surface": True}, [])]


def test_a_draft_by_sight_with_no_picture_tells_nothing(monkeypatch, request):
    lc, brain, said, looked = drafted_by_sight(monkeypatch)
    prepare_board(lc, request)
    lc.picture_request.screen.pixels = lambda: _failed_capture()
    lc.pre_sight = lc._see_ahead(lc.pre_snap)
    assert lc.pre_sight[0].result(timeout=2) is None

    speak(lc, said)
    assert wait_until(lambda: lc.drafter.current.is_done)

    assert brain.calls == [] and looked == []


def _failed_capture() -> Pixels:
    pixels = Pixels()
    pixels.image = None
    return pixels


@pytest.mark.parametrize("enabled, sight", [(False, True), (False, False), (True, False)])
def test_drafting_by_sight_has_its_own_switch(monkeypatch, request, enabled, sight):
    lc, brain, said, _ = drafted_by_sight(monkeypatch, {"enabled": enabled, "sight": sight})
    prepare_board(lc, request)
    assert lc.pre_sight[0].result(timeout=2) is not None

    speak(lc, said)

    if sight:
        assert wait_until(lambda: brain.calls == [said])
    else:
        assert lc.drafter.calls == 0 and brain.calls == []


def test_words_that_do_not_start_like_a_command_are_not_drafted_by_sight(monkeypatch, request):
    said = "for a time for the free three"
    brain = SeeingBrain(["done"])
    lc, ex, local, cloud, _ = planned_live(monkeypatch, brain, table={said: [(0, "none", BRAIN, None, said)]},
                                           settings={"draft": {"enabled": False, "sight": True, "quiet_ms": 120, "max_calls": 3}})
    lc.router.tasks = False
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    prepare_board(lc, request)
    assert lc.pre_sight[0].result(timeout=2) is not None

    speak(lc, said)

    assert lc.drafter.calls == 0 and brain.calls == []


@pytest.mark.parametrize("drafted, wanted, same", [
    ("afreta el triangulo verde", "apreta el triangulo verde", True),
    ("prieta la cruz negra", "aprieta la cruz negra", True),
    ("apreta el triangulo verde", "apreta el triangulo rojo", False),      # another thing
    ("borra el circulo rojo", "apreta el circulo rojo", False),            # another verb
    ("apreta eso", "afreta eso", False),                                   # too short to tell
])
def test_a_verb_heard_a_letter_off_is_the_same_request_and_nothing_else_is(drafted, wanted, same):
    from runtime.draft import same_but_the_verb
    assert same_but_the_verb(drafted, wanted) is same


def test_a_draft_for_a_verb_heard_a_letter_off_is_kept_and_taken_for_the_settled_words():
    from runtime.draft import same_but_the_verb
    drafter = Drafter()
    plan = lambda: iter(parse("press #1 300 200\ndone"))

    assert drafter.ask("afreta el triángulo verde", "es", SNAP, plan, same_but_the_verb)
    assert not drafter.ask("apreta el triángulo verde", "es", SNAP, plan, same_but_the_verb)      # no second call
    assert drafter.take("Apreta el triángulo verde.") is None                                     # exact words: not these
    draft = drafter.take("Apreta el triángulo verde.", same_but_the_verb)

    assert draft is not None and [a.line() for a in draft.lines()] == ["press #1 300 200", "done"]
