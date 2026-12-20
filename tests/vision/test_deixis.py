import numpy as np
import pytest

from runtime import lang as L
from runtime.audio import stamped
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.deixis.clauses import deictic_clause
from runtime.deixis.enums import Deed
from runtime.deixis.heard import heard_from, tokens_of
from runtime.deixis.lines import lines_for
from runtime.deixis.ontop import OnTop
from runtime.deixis.pointing import Pointing
from runtime.deixis.under import element_at
from runtime.deixis.vocabulary import vocabulary
from runtime.executor import DONE, REFUSED, Result
from runtime.fast import Router
from runtime.live import LiveCommand, listen
from runtime.pointer import PointerRecorder, PointerSample
from runtime.safety import StopFlag
from runtime.session import Report
from transcription.base import Update

from tests.support.local_draft_fakes import Screen, arm


def router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def screen() -> Snapshot:
    return Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder", "pid": 1},
                    binding=Binding("Notes"), elements=[
        Element(1, "AXRow", "row", "Informe.pdf", frame=[200.0, 100.0, 600.0, 20.0]),
        Element(2, "AXRow", "row", "Presupuesto.xlsx", frame=[200.0, 120.0, 600.0, 20.0]),
        Element(3, "AXCell", "cell", "Presupuesto.xlsx", frame=[200.0, 120.0, 300.0, 20.0]),
        Element(5, "AXButton", "button", "Compartir", frame=[900.0, 40.0, 30.0, 30.0]),
        Element(8, "AXButton", "button", "Vaciar", frame=[980.0, 40.0, 30.0, 30.0], enabled=False),
        Element(6, "AXTextArea", "textarea", "Cuerpo", frame=[300.0, 500.0, 500.0, 200.0]),
    ])


class Still(PointerRecorder):
    def __init__(self, x: float, y: float, now: float = 2.0):
        super().__init__(source=None, clock=lambda: now)
        self.x, self.y, self.events = x, y, []

    def start(self) -> None:
        self.events.append("start")
        for step in range(150):
            self.trail.add(PointerSample(step * 0.02, self.x, self.y))

    def stop(self) -> None:
        self.events.append("stop")
        self.trail.clear()


def heard(text: str, times: list[tuple[float, float]], seq: int = 1, exact: bool = True) -> Update:
    words = [(word, 1.0) for word in text.split()]
    return Update(2.0, text, words, [], "es", 0.0, seq=seq, word_times=times, word_times_exact=exact)


OPEN_THIS = ("abrí esto", [(0.30, 0.52), (0.58, 0.84)])


# ------------------------------------------------------------------------------ word times
def test_words_are_placed_on_the_pointers_clock_before_the_time_the_decode_took():
    update = Update(2.0, "abrí esto", [("abrí", 1.0), ("esto", 1.0)], [], "es", 100.0,
                    word_times=[(0.3, 0.5), (0.6, 0.8)], word_times_exact=True)

    placed = heard_from(update, now_in_seconds=10.0)
    times = [(round(word.start_in_seconds, 3), round(word.end_in_seconds, 3)) for word in placed.words]

    assert placed.is_exact
    assert times == [(8.2, 8.4), (8.5, 8.7)]


def test_words_are_placed_from_when_the_streams_first_audio_was_captured_however_late_the_decode_is_read():
    update = Update(2.0, "abrí esto", [("abrí", 1.0), ("esto", 1.0)], [], "es", 100.0,
                    word_times=[(0.3, 0.5), (0.6, 0.8)], word_times_exact=True)

    placed = heard_from(update, now_in_seconds=10.0, origin_in_seconds=5.0)
    times = [(round(word.start_in_seconds, 3), round(word.end_in_seconds, 3)) for word in placed.words]

    assert times == [(5.3, 5.5), (5.6, 5.8)]


def test_words_with_no_times_are_spread_by_their_length_and_marked_approximate():
    update = Update(1.0, "abrí esto", [("abrí", 1.0), ("esto", 1.0)], [], "es", 0.0)

    placed = heard_from(update, now_in_seconds=1.0)

    assert not placed.is_exact
    assert [(word.start_in_seconds, word.end_in_seconds) for word in placed.words] == [(0.0, 0.5), (0.5, 1.0)]


# ------------------------------------------------------------------------------ which clauses point
@pytest.mark.parametrize("code, said, deed", [
    ("es", "abrí esto", Deed.OPEN),
    ("es", "abrí este archivo", Deed.OPEN),
    ("es", "borrá ese", Deed.DELETE),
    ("es", "pegalo acá", Deed.PASTE),
    ("es", "qué dice esto", Deed.NAME),
    ("es", "abrí esto por favor", Deed.OPEN),
    ("en", "open that one", Deed.OPEN),
    ("en", "paste it here", Deed.PASTE),
    ("en", "click here", Deed.PRESS),
    ("en", "what is this", Deed.NAME),
])
def test_a_verb_and_a_pointing_word_make_a_pointing_clause(code, said, deed):
    clause = deictic_clause(tokens_of(said), code, router().pack(code))

    assert clause is not None and clause.deed is deed


@pytest.mark.parametrize("code, said", [
    ("en", "search for this old house"),
    ("es", "buscá esta casa vieja"),
    ("es", "abrí Safari"),
    ("en", "copy this and that"),
    ("es", "hacé eso"),
])
def test_a_clause_that_says_more_than_a_pointing_word_does_not_point(code, said):
    assert deictic_clause(tokens_of(said), code, router().pack(code)) is None


@pytest.mark.parametrize("code", ["es", "en"])
def test_every_verb_that_can_point_is_one_the_rules_already_know(code):
    known = {tuple(L.fold(str(verb)).split()) for verbs in L.load(code).fast["verbs"].values() for verb in verbs}

    assert {phrase for phrase, _ in vocabulary(code).deeds} <= known


# ------------------------------------------------------------------------------ what is under the pointer
def test_the_smallest_enabled_element_under_the_point_is_the_one_pointed_at():
    assert element_at(screen(), 250.0, 130.0).id == 3
    assert element_at(screen(), 600.0, 130.0).id == 2


def test_a_disabled_element_or_an_empty_place_is_nothing():
    assert element_at(screen(), 995.0, 55.0) is None
    assert element_at(screen(), 50.0, 900.0) is None


# ------------------------------------------------------------------------------ the lines
def test_each_deed_writes_the_line_a_rule_or_the_selector_would():
    row, button, field = screen().get(1), screen().get(5), screen().get(6)

    assert lines_for(Deed.OPEN, row) == ("open #1",)
    assert lines_for(Deed.PRESS, button) == ("press #5",)
    assert lines_for(Deed.COPY, row) == ("copy #1",)
    assert lines_for(Deed.PASTE, field) == ("paste #6",)
    assert lines_for(Deed.DELETE, row) == ("press #1", "key cmd+backspace")
    assert lines_for(Deed.NAME, button) == ('note #5 "Compartir"',)


def test_a_deed_the_element_cannot_take_resolves_to_nothing():
    row, button = screen().get(1), screen().get(5)

    assert lines_for(Deed.PASTE, row) is None
    assert lines_for(Deed.DELETE, button) is None


def test_a_label_read_back_cannot_break_out_of_its_line():
    tricky = Element(9, "AXButton", "button", 'Ok" \n press #1', frame=[0.0, 0.0, 10.0, 10.0])

    assert lines_for(Deed.NAME, tricky) == ('note #9 "Ok\\" press #1"',)


# ------------------------------------------------------------------------------ the pointer, only while speaking
def test_with_pointing_off_the_pointer_is_never_read():
    recorder = Still(500.0, 130.0)
    pointing = Pointing(recorder, router(), enabled=lambda: False)

    pointing.begin()
    pointing.hear(heard(*OPEN_THIS))

    assert recorder.events == []
    assert pointing.resolve("abrí esto", "es", screen) is None


def test_the_end_of_a_sentence_stops_the_pointer_and_forgets_it_and_its_words():
    recorder = Still(500.0, 130.0)
    pointing = Pointing(recorder, router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard(*OPEN_THIS))

    pointing.end()

    assert recorder.events == ["start", "stop"]
    assert len(recorder.trail) == 0
    assert pointing.resolve("abrí esto", "es", screen) is None


def test_the_screen_is_not_read_for_a_sentence_that_does_not_point():
    pointing = Pointing(Still(500.0, 130.0), router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard("agregá el más barato", [(0.3, 0.6), (0.6, 0.7), (0.7, 0.9), (0.9, 1.3)]))

    def no_screen() -> Snapshot:
        raise AssertionError("the screen was read")

    assert pointing.resolve("agregá el más barato", "es", no_screen) is None


def test_the_pointer_on_a_row_while_the_word_is_said_opens_that_row():
    pointing = Pointing(Still(600.0, 110.0), router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard(*OPEN_THIS))

    pointed = pointing.resolve("abrí esto", "es", screen)

    assert pointed.lines == ("open #1",) and pointed.is_exact and pointed.targets == 1


def test_a_clause_resolved_while_the_user_speaks_waits_for_the_margin_after_its_word():
    class Waiting(Still):
        def wait_until(self, seconds: float) -> None:
            self.events.append(round(seconds, 2))

    recorder = Waiting(600.0, 110.0)
    pointing = Pointing(recorder, router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard(*OPEN_THIS))

    pointing.resolve("abrí esto", "es", screen)

    assert recorder.events == ["start", 1.24]


# ------------------------------------------------------------------------------ through the live command
class Executor:
    dry_run = False

    def __init__(self, statuses=None):
        self.stop, self.browser, self.last_opened, self.takeover = StopFlag(), None, None, None
        self.statuses, self.ran = statuses or {}, []

    def run(self, action, snap, lang, wait=True):
        self.ran.append((action.line(), snap))
        return Result(self.statuses.get(action.line(), DONE), action.line())

    def wait_front(self, path, timeout=4.0):
        return True


class Session:
    def __init__(self):
        self.reader, self.brain, self.calls, self.first_snaps = Screen(), object(), [], []

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None):
        self.calls.append(transcript)
        self.first_snaps.append(first_snap)
        report = Report(lang=lang, transcript=transcript)
        report.actions = [{"line": "press #5", "status": DONE, "detail": "", "fallback": None, "risk": None,
                           "ms": 1.0, "t": 1.0}]
        return report


def live_command(recorder, statuses=None) -> tuple[LiveCommand, Executor, Session, list]:
    notes, executor, session = [], Executor(statuses), Session()
    live = LiveCommand(session, executor, router=router(), log=lambda *_: None, decide=notes.append, pointer=recorder)
    live.pointing.enabled = lambda: True
    arm(live, screen())
    return live, executor, session, notes


def fake_speech_started(live: LiveCommand) -> None:
    def started() -> None:
        arm(live, screen())

    live.speech_started = started


def test_a_pointing_sentence_runs_the_resolved_line_on_the_screen_it_was_resolved_on():
    live, executor, session, notes = live_command(Still(600.0, 130.0))
    live.pointing.begin()
    live.pointing.hear(heard(*OPEN_THIS))
    resolved_snapshot = live.pre_snap
    report = live.finish("abrí esto", "es")
    assert live.pre_snap is None
    live.close()

    assert [line for line, _ in executor.ran] == ["open #2"]
    assert executor.ran[0][1] is resolved_snapshot
    assert live.pre_snap is None
    assert session.calls == []
    assert [a["line"] for a in report.actions] == ["open #2"]


def test_the_decision_note_says_a_word_pointed_and_how_its_time_was_known_but_not_where():
    live, _, _, notes = live_command(Still(600.0, 130.0))
    live.pointing.begin()
    live.pointing.hear(heard(*OPEN_THIS))
    live.finish("abrí esto", "es")
    live.close()
    assert notes[-1]["route"] == "pointer" and notes[-1]["deixis"] == {"resolved": 1, "time": "exact"}
    assert set(notes[-1]) == {"intent", "words", "deixis", "time", "route", "did", "front", "private",
                              "draft", "draft_calls", "local_draft", "lines", "mode"}
    non_time_fields = {key: entry for key, entry in notes[-1].items() if key != "time"}
    assert not any(number in repr(non_time_fields) for number in ("600", "130"))


def test_a_no_to_a_pointed_delete_ends_the_command():
    live, executor, _, _ = live_command(Still(600.0, 110.0), statuses={"key cmd+backspace": REFUSED})
    live.pointing.begin()
    live.pointing.hear(heard("borrá ese", [(0.30, 0.55), (0.60, 0.80)]))

    report = live.finish("borrá ese", "es")
    live.close()

    assert [line for line, _ in executor.ran] == ["press #1", "key cmd+backspace"]
    assert report.refused


def test_a_sentence_pointing_at_nothing_goes_the_usual_way():
    live, executor, session, _ = live_command(Still(50.0, 900.0))
    live.pointing.begin()
    live.pointing.hear(heard(*OPEN_THIS))

    live.finish("abrí esto", "es")
    live.close()

    assert executor.ran == []
    assert session.calls == ["abrí esto"]


class Speech:
    def __init__(self):
        self.decodes = 0

    def stream(self):
        return self

    def feed(self, chunk):
        self.decodes += 1
        return [heard(*OPEN_THIS, seq=self.decodes)]

    def finish(self):
        return heard(*OPEN_THIS, seq=self.decodes)


def test_the_pointer_is_read_from_the_first_sound_to_the_end_of_the_sentence_and_then_forgotten():
    recorder = Still(600.0, 130.0)
    live, executor, _, _ = live_command(recorder)
    fake_speech_started(live)
    loud, quiet = np.full(1280, 0.2, dtype=np.float32), np.zeros(1280, dtype=np.float32)

    reports = list(listen([quiet] * 3 + [loud] * 6 + [quiet] * 8, Speech(), live, "es", once=True))
    events = list(recorder.events)
    live.close()

    assert events == ["start", "stop"]
    assert len(recorder.trail) == 0
    assert [a["line"] for a in reports[0].actions] == ["open #2"]
    assert [line for line, _ in executor.ran] == ["open #2"]


def test_closing_the_live_command_stops_a_pointer_still_being_read():
    recorder = Still(600.0, 130.0)
    live, _, _, _ = live_command(recorder)
    live.pointing.begin()

    live.close()

    assert recorder.events == ["start", "stop"]
    assert len(recorder.trail) == 0


def test_a_typed_request_does_not_receive_the_screen_read_for_the_previous_speech():
    live, _, session, _ = live_command(Still(50.0, 900.0))
    fake_speech_started(live)
    live.speech_started()
    live.start()

    live.finish("abrí esto", "es")
    live.close()

    assert session.first_snaps == [None]


class Moving(Still):
    def start(self) -> None:
        self.events.append("start")
        for step in range(150):
            seconds = step * 0.02
            x, y = (600.0, 110.0) if seconds < 1.0 else (500.0, 600.0)
            self.trail.add(PointerSample(seconds, x, y))


def test_two_pointing_words_planned_as_one_task_resolve_to_two_places():
    live, executor, session, _ = live_command(Moving(0.0, 0.0))
    live.cloud = Session()
    live.pointing.begin()
    words = "copy this and paste it here"
    live.pointing.hear(heard(words, [(0.3, 0.55), (0.6, 0.8), (0.85, 0.95), (1.0, 1.3), (1.32, 1.4), (1.45, 1.7)]))

    live.finish(words, "en")
    live.close()

    assert [line for line, _ in executor.ran] == ["copy #1", "paste #6"]
    assert session.calls == [] and live.cloud.calls == []


class LeftAtRestThenNudged(Still):
    """A pointer nobody had moved for long, still while the word is said, nudged well after it."""

    def start(self) -> None:
        self.events.append("start")
        self._was_resting = True
        for step in range(150):
            seconds = step * 0.02
            self.trail.add(PointerSample(seconds, self.x, self.y + (10.0 if seconds >= 2.5 else 0.0)))


def test_a_pointer_at_rest_through_the_word_does_not_point_when_it_is_nudged_after_it():
    pointing = Pointing(LeftAtRestThenNudged(600.0, 110.0), router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard(*OPEN_THIS))

    assert pointing.resolve("abrí esto", "es", screen) is None


def test_a_repeated_clause_missing_from_a_new_decode_does_not_take_the_first_clauses_word():
    pointing = Pointing(Moving(0.0, 0.0), router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard("abrí esto y abrí esto", [(0.3, 0.5), (0.55, 0.7), (0.75, 0.8), (1.4, 1.6), (1.65, 1.9)]))
    first = pointing.resolve("abrí esto", "es", screen)
    pointing.hear(heard("abrí esto y abrir esto", [(0.3, 0.5), (0.55, 0.7), (0.75, 0.8), (1.4, 1.6), (1.65, 1.9)],
                        seq=2))

    second = pointing.resolve("abrí esto", "es", screen)

    assert first.lines == ("open #1",)
    assert second is None


class Accessibility:
    """What the system's hit-test finds on top at each point, and what each element is inside."""

    def __init__(self, on_top: str, parents: dict[str, str]):
        self.on_top, self.parents, self.asked = on_top, parents, []

    def element_at(self, pid, x, y):
        self.asked.append((pid, x, y))
        return self.on_top

    def attr_raw(self, handle, name):
        return self.parents.get(handle) if name == "AXParent" else None


def page_with_a_cookie_dialog() -> Snapshot:
    return Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 7}, elements=[
        Element(4, "AXLink", "link", "Términos", frame=[300.0, 300.0, 60.0, 18.0], in_web=True, handle="link"),
        Element(9, "AXButton", "button", "Aceptar", frame=[250.0, 280.0, 200.0, 60.0], in_web=True, handle="accept"),
    ])


PAGE_PARENTS = {"link-text": "link", "link": "paragraph", "paragraph": "page", "accept": "dialog", "dialog": "page"}


def pointed_on_the_page(on_top: str) -> tuple:
    accessibility = Accessibility(on_top, PAGE_PARENTS)
    pointing = Pointing(Still(320.0, 309.0), router(), enabled=lambda: True, on_top=OnTop(accessibility))
    pointing.begin()
    pointing.hear(heard("tocá esto", [(0.30, 0.52), (0.58, 0.84)]))
    return pointing.resolve("tocá esto", "es", page_with_a_cookie_dialog), accessibility


def test_an_element_covered_by_a_dialog_is_not_what_the_pointer_points_at():
    pointed, accessibility = pointed_on_the_page(on_top="accept")

    assert pointed is None
    assert accessibility.asked == [(7, 320.0, 309.0)]


@pytest.mark.parametrize("on_top", ["link", "link-text", "paragraph"])
def test_the_element_on_top_or_inside_or_around_the_one_pointed_at_confirms_it(on_top):
    pointed, _ = pointed_on_the_page(on_top=on_top)

    assert pointed is not None and pointed.lines == ("press #4",)


BOARD = Element(11, "AXImage", "canvas", "drawing surface 800 wide 500 high", frame=[100.0, 200.0, 800.0, 500.0],
                in_web=True)


@pytest.mark.parametrize("deed, line", [(Deed.PRESS, "press #11 250 120"), (Deed.OPEN, "open #11 250 120")])
def test_pointing_at_a_drawing_surface_names_the_point_the_pointer_was_on(deed, line):
    assert lines_for(deed, BOARD, (350.4, 319.6)) == (line,)


@pytest.mark.parametrize("deed", [Deed.COPY, Deed.PASTE, Deed.DELETE, Deed.NAME])
def test_a_deed_with_no_point_form_on_a_drawing_surface_goes_the_usual_way(deed):
    assert lines_for(deed, BOARD, (350.0, 320.0)) is None


def test_a_click_said_over_a_drawing_surface_presses_where_the_pointer_stayed():
    board = Snapshot(app={"name": "Safari", "pid": 7}, elements=[BOARD])
    pointing = Pointing(Still(350.0, 320.0), router(), enabled=lambda: True)
    pointing.begin()
    pointing.hear(heard("tocá acá", [(0.30, 0.52), (0.56, 0.80)]))

    pointed = pointing.resolve("tocá acá", "es", lambda: board)

    assert pointed is not None and pointed.lines == ("press #11 250 120",)


CAPTURE_STARTS_AT = 100.0


class ButtonThenRow(Still):
    """On the button until 0.76 s into the sentence's audio, then on row 1: on the clock the
    microphone stamps its chunks with."""

    def start(self) -> None:
        self.events.append("start")
        for step in range(200):
            seconds = CAPTURE_STARTS_AT - 1.0 + step * 0.02
            x, y = (915.0, 55.0) if seconds < CAPTURE_STARTS_AT + 0.76 else (600.0, 110.0)
            self.trail.add(PointerSample(seconds, x, y))


class StreamingSpeech:
    """Each decode covers the audio fed so far and says "tocá acá", "acá" at 0.55 to 0.70 s."""

    def __init__(self):
        self.fed, self.decodes = 0, 0

    def stream(self):
        return self

    def feed(self, chunk):
        self.fed += len(chunk)
        self.decodes += 1
        return [self.update()]

    def finish(self):
        return self.update()

    def update(self) -> Update:
        return Update(self.fed / 16000, "tocá acá", [("tocá", 1.0), ("acá", 1.0)], [], "es", 0.0, seq=self.decodes,
                      word_times=[(0.30, 0.50), (0.55, 0.70)], word_times_exact=True)


def lagging_microphone(chunks, now: list[float], lag_in_seconds: float):
    """The chunks stamped with when they were captured, read `lag_in_seconds` later."""
    for index, samples in enumerate(chunks):
        captured_at = CAPTURE_STARTS_AT + (index + 1) * len(samples) / 16000
        now[0] = captured_at + lag_in_seconds
        yield stamped(samples, captured_at)


@pytest.mark.parametrize("lag_in_seconds", [0.3, 0.6, 1.0])
def test_a_listening_thread_behind_the_microphone_still_resolves_the_word_to_where_the_pointer_was(lag_in_seconds):
    now = [0.0]
    recorder = ButtonThenRow(0.0, 0.0)
    recorder.clock = lambda: now[0]
    live, executor, _, _ = live_command(recorder)
    fake_speech_started(live)
    loud, quiet = np.full(1280, 0.2, dtype=np.float32), np.zeros(1280, dtype=np.float32)
    chunks = lagging_microphone([quiet] * 3 + [loud] * 6 + [quiet] * 8, now, lag_in_seconds)

    list(listen(chunks, StreamingSpeech(), live, "es", once=True))
    live.close()

    assert [line for line, _ in executor.ran] == ["press #5"]
