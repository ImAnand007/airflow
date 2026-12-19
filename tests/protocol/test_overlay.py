"""The overlay's wire format, its runtime client and the pure view/geometry logic, with
fakes only: no AppKit, no helper process, no window and no screen."""
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from desktop.overlay import client
from desktop.overlay.client import NullOverlay, Overlay
from desktop.overlay.protocol import (
    ANSWER_LINES,
    Answer,
    Clear,
    Confirm,
    Quit,
    Ring,
    State,
    Transcript,
    ViewState,
    flip,
    parse,
    screen_containing,
    window_frame,
    wrap_lines,
)

ROOT = Path(client.__file__).resolve().parents[2]


# ---------------------------------------------------------------- protocol
MESSAGES = [
    State("idle"),
    State("listening"),
    Transcript("hola che"),
    Transcript("hola che", "es"),
    Ring([100, 50, 200, 30], "botón", 900),
    Ring([0, 0, 10, 10]),
    Confirm("¿Mando el mail?", 8),
    Answer("El primer titular es sobre el clima.", 8),
    Answer("Listo, lo pegué en el documento.", 5),
    Clear(),
    Quit(),
]


@pytest.mark.parametrize("msg", MESSAGES)
def test_every_message_survives_the_round_trip(msg):
    line = msg.to_json()
    assert "\n" not in line
    assert parse(line) == msg


def test_parse_tolerates_whitespace_and_newlines():
    assert parse('{"type":"state","value":"acting"}\n') == State("acting")
    assert parse('  {"type":"clear"}  ') == Clear()


@pytest.mark.parametrize("line", [
    "", "   ", "not json", "{", "[]", "null", "42", '"state"', b"{}",
    '{"type":"nope"}', '{"type":null}',
    '{"type":"state"}', '{"type":"state","value":"dancing"}', '{"type":"state","value":3}',
    '{"type":"transcript"}', '{"type":"transcript","text":5}',
    '{"type":"ring"}', '{"type":"ring","frame":[1,2,3]}', '{"type":"ring","frame":"abcd"}',
    '{"type":"ring","frame":[1,2,3,4],"ms":"soon"}',
    '{"type":"confirm"}', '{"type":"confirm","question":"x"}',
    '{"type":"confirm","question":"x","seconds":-1}',
    '{"type":"answer"}', '{"type":"answer","text":5}',
    '{"type":"answer","text":"x","seconds":-1}',
])
def test_garbage_is_none_never_an_exception(line):
    assert parse(line) is None


def test_impossible_messages_cannot_be_built():
    with pytest.raises(ValueError):
        State("dancing")
    with pytest.raises(ValueError):
        Ring([1, 2, 3])
    with pytest.raises(ValueError):
        Confirm("x", -2)
    with pytest.raises(ValueError):
        Answer(5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Answer("x", -1)


def test_flip_moves_the_origin_to_the_bottom_left():
    assert flip([100, 50, 200, 30], 900) == [100, 820, 200, 30]
    assert flip((0, 0, 900, 40), 900) == [0, 860, 900, 40]


# ---------------------------------------------------------------- displays
MAIN = (0.0, 0.0, 1920.0, 1080.0)
RIGHT = (1920.0, 0.0, 1280.0, 1080.0)
SCREENS = [MAIN, RIGHT]


def test_screen_containing_finds_the_display_under_a_frame():
    assert screen_containing([100, 50, 200, 30], SCREENS, 1080.0) == 0
    assert screen_containing([2000, 100, 200, 30], SCREENS, 1080.0) == 1
    assert screen_containing([5000, 100, 10, 10], SCREENS, 1080.0) == 0   # off-screen -> main


def test_window_frame_makes_a_frame_local_to_its_display():
    local = window_frame([2000, 100, 200, 30], RIGHT, 1080.0)
    assert local == [80.0, 950.0, 200.0, 30.0]
    assert window_frame([100, 50, 200, 30], MAIN, 1080.0) == [100.0, 1000.0, 200.0, 30.0]


def test_a_ring_is_drawn_only_in_the_window_of_its_display():
    main = ViewState(SCREENS, 1080.0, 0)
    right = ViewState(SCREENS, 1080.0, 1)
    msg = Ring([2000, 100, 200, 30], "x", 1000)
    assert main.apply(msg, 0.0) is False
    assert main.ring is None
    assert right.apply(msg, 0.0) is True
    assert right.ring == ([80.0, 950.0, 200.0, 30.0], "x", 1.0)


def test_the_status_pill_only_belongs_to_the_main_display():
    main = ViewState(SCREENS, 1080.0, 0)
    right = ViewState(SCREENS, 1080.0, 1)
    assert main.apply(Transcript("hola"), 0.0) is True
    assert right.apply(Transcript("hola"), 0.0) is False
    assert main.text == "hola"
    assert right.text == ""


# ---------------------------------------------------------------- view timing
def test_idle_clears_the_transcript_after_a_short_delay():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Transcript("hola"), 0.0)
    state.apply(State("idle"), 0.0)
    assert state.tick(1.0) is False
    assert state.text == "hola"
    assert state.tick(1.49) is False
    assert state.text == "hola"
    assert state.tick(1.5) is True
    assert state.text == ""


def test_a_new_state_or_transcript_cancels_the_clear_delay():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Transcript("hola"), 0.0)
    state.apply(State("idle"), 0.0)
    state.apply(State("listening"), 1.0)
    assert state.tick(2.0) is False
    assert state.text == "hola"
    state.apply(State("idle"), 3.0)
    state.apply(Transcript("chau"), 4.0)
    assert state.tick(5.0) is False
    assert state.text == "chau"


def test_expiring_the_last_ring_asks_for_a_redraw():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Ring([100, 50, 200, 30], "here", 1000), 0.0)
    assert state.tick(0.5) is True
    assert state.ring is not None
    assert state.tick(1.0) is True
    assert state.ring is None
    assert state.tick(1.1) is False


def test_clear_resets_the_whole_window():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Transcript("hola"), 0.0)
    state.apply(Ring([100, 50, 200, 30], "x", 1000), 0.0)
    state.apply(State("idle"), 0.0)
    assert state.apply(Clear(), 0.5) is True
    assert state.text == ""
    assert state.value == "idle"
    assert state.ring is None
    assert state.text_until is None
    assert state.answer is None


# ---------------------------------------------------------------- the answer
def test_the_answer_is_shown_on_the_main_display_only():
    main = ViewState(SCREENS, 1080.0, 0)
    right = ViewState(SCREENS, 1080.0, 1)
    assert main.apply(Answer("Te contesto", 8), 0.0) is True
    assert right.apply(Answer("Te contesto", 8), 0.0) is False
    assert main.answer == ("Te contesto", 8.0)
    assert right.answer is None


def test_the_answer_stays_until_its_time_is_over():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Answer("Te contesto", 3), 0.0)
    assert state.tick(2.9) is False
    assert state.answer == ("Te contesto", 3.0)
    assert state.tick(3.0) is True
    assert state.answer is None
    assert state.tick(4.0) is False


def test_a_new_transcript_takes_the_answer_away_early():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Answer("Te contesto", 30), 0.0)
    assert state.apply(Transcript("che, buscá otra cosa"), 1.0) is True
    assert state.answer is None


def test_listening_takes_the_answer_away_early():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Answer("Te contesto", 30), 0.0)
    assert state.apply(State("listening"), 1.0) is True
    assert state.answer is None


def test_another_state_leaves_the_answer_alone():
    state = ViewState(SCREENS, 1080.0, 0)
    state.apply(Answer("Te contesto", 30), 0.0)
    state.apply(State("acting"), 1.0)
    assert state.answer == ("Te contesto", 30.0)


# ---------------------------------------------------------------- wrapping
def test_wrapping_keeps_a_short_text_on_one_line():
    assert wrap_lines("hola che", 40) == ["hola che"]


def test_wrapping_breaks_at_the_width():
    assert wrap_lines("uno dos tres cuatro", 7) == ["uno dos", "tres", "cuatro"]


def test_wrapping_shows_at_most_the_line_budget_with_an_ellipsis():
    lines = wrap_lines("uno dos tres cuatro cinco seis siete ocho", 7, 2)
    assert lines == ["uno dos", "tres…"]
    assert len(lines) <= ANSWER_LINES


def test_wrapping_an_empty_text_is_no_lines():
    assert wrap_lines("", 40) == []
    assert wrap_lines("   ", 40) == []
    assert wrap_lines("hola", 0) == []
    assert wrap_lines("hola", 40, 0) == []


# ---------------------------------------------------------------- client
class FakeStdin:
    def __init__(self, broken: bool = False) -> None:
        self.lines: list[str] = []
        self.closed = False
        self.broken = broken

    def write(self, text: str) -> None:
        if self.broken:
            raise BrokenPipeError("helper gone")
        self.lines.append(text)

    def flush(self) -> None:
        if self.broken:
            raise BrokenPipeError("helper gone")

    def close(self) -> None:
        self.closed = True


class FakeProcess:
    def __init__(self, broken: bool = False) -> None:
        self.stdin = FakeStdin(broken)
        self.waited = False
        self.terminated = False

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def terminate(self) -> None:
        self.terminated = True


def started(broken: bool = False):
    proc = FakeProcess(broken)
    seen: dict = {}

    def factory(argv, cwd):
        seen["argv"], seen["cwd"] = argv, cwd
        return proc

    overlay = Overlay(process_factory=factory)
    assert overlay.start() is True
    return overlay, proc, seen


def started_with(proc):
    overlay = Overlay(process_factory=lambda argv, cwd: proc)
    assert overlay.start() is True
    return overlay, proc


class GateStdin:
    """Writes block until the gate opens, so the queue can be filled with no real pipe."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.closed = False

    def write(self, text: str) -> None:
        self.entered.set()
        self.gate.wait(2.0)
        self.lines.append(text)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class GatedProcess:
    """A helper that reads once the gate opens and exits when asked."""

    def __init__(self) -> None:
        self.stdin = GateStdin()

    def wait(self, timeout=None):
        return 0


class FrozenStdin:
    def write(self, text: str) -> None:
        raise BrokenPipeError("helper gone")

    def flush(self) -> None:
        raise BrokenPipeError("helper gone")

    def close(self) -> None:
        pass


class HangingProcess:
    """A helper that never reads and never exits: stop must kill it, not wait for it."""

    def __init__(self, stdin=None) -> None:
        self.stdin = stdin or FrozenStdin()
        self.timeout = None
        self.killed = False

    def wait(self, timeout=None):
        self.timeout = timeout
        raise subprocess.TimeoutExpired("helper", timeout)

    def kill(self) -> None:
        self.killed = True


def test_start_spawns_the_helper_module_from_the_repository_root():
    overlay, _, seen = started()
    assert seen["argv"] == [sys.executable, "-m", "desktop.overlay.app"]
    assert Path(seen["cwd"]) == ROOT
    assert overlay.start() is True                    # idempotent: one helper, not two
    overlay.stop()


def test_every_method_writes_one_line():
    overlay, proc, _ = started()
    overlay.state("listening")
    overlay.transcript("hola che", "es")
    overlay.ring([10, 20, 30, 40], "botón", 500)
    overlay.confirm("¿Mando?", 6)
    overlay.answer("Listo, lo pegué en el documento.", 5)
    overlay.clear()
    overlay.draw("circle", [1, 2, 3, 4], "acá")
    overlay.draw("arrow", [5, 6, 7, 8])
    overlay.stop()
    assert [parse(line) for line in proc.stdin.lines] == [
        State("listening"),
        Transcript("hola che", "es"),
        Ring([10, 20, 30, 40], "botón", 500),
        Confirm("¿Mando?", 6),
        Answer("Listo, lo pegué en el documento.", 5),
        Clear(),
        Ring([1, 2, 3, 4], "acá", 1200),
        Ring([5, 6, 7, 8], "arrow", 1200),
        Quit(),
    ]


def test_bad_values_are_ignored_instead_of_raising():
    overlay, proc, _ = started()
    overlay.state("dancing")
    overlay.transcript(None)                          # type: ignore[arg-type]
    overlay.ring([1, 2, 3])
    overlay.ring([1, 2, 3, 4], ms=-5)
    overlay.confirm("x", -1)
    overlay.answer(None)                              # type: ignore[arg-type]
    overlay.answer("x", -1)
    assert proc.stdin.lines == []
    overlay.stop()


class NeverWritten:
    def write(self, text: str) -> None:
        raise AssertionError(f"wrote after the pipe broke: {text!r}")

    def flush(self) -> None:
        raise AssertionError("flushed after the pipe broke")

    def close(self) -> None:
        pass


def test_a_dead_helper_turns_the_client_into_a_noop():
    overlay, proc, _ = started(broken=True)
    overlay.state("listening")
    overlay.transcript("hola")
    overlay.stop()                                   # settles the writer before the swap
    assert proc.stdin.lines == []
    proc.stdin = NeverWritten()
    overlay.clear()
    overlay.stop()                                   # nothing may raise after the pipe broke


def test_start_reports_a_helper_that_could_not_run():
    calls = []

    def factory(argv, cwd):
        calls.append((argv, cwd))
        raise OSError("no AppKit here")

    overlay = Overlay(process_factory=factory)
    assert overlay.start() is False
    overlay.state("idle")
    overlay.stop()
    assert len(calls) == 1


def test_stop_says_quit_and_closes_stdin():
    overlay, proc, _ = started()
    overlay.state("idle")
    overlay.stop()
    assert proc.stdin.closed
    assert proc.waited
    assert [parse(line) for line in proc.stdin.lines] == [State("idle"), Quit()]
    overlay.transcript("después del stop")           # no process left: a no-op
    assert len(proc.stdin.lines) == 2


def test_public_methods_do_not_block_when_the_helper_stalls():
    overlay, proc = started_with(GatedProcess())
    overlay.ring([0, 0, 1, 1], "block")
    assert proc.stdin.entered.wait(2.0)              # the writer is now blocked writing
    start = time.monotonic()
    for i in range(500):
        overlay.transcript(f"t{i}")
        overlay.state("acting")
        overlay.ring([i, i, 1, 1], "r")
    assert time.monotonic() - start < 1.0
    proc.stdin.gate.set()
    overlay.stop()


def test_a_full_queue_coalesces_transcripts_and_states_but_keeps_rings():
    overlay, proc = started_with(GatedProcess())
    overlay.ring([0, 0, 10, 10], "first")
    assert proc.stdin.entered.wait(2.0)              # writer blocked: the queue is ours
    for i in range(client.QUEUE_MAX):
        overlay.transcript(f"t{i}")
    overlay.transcript("t64")                        # full: the oldest transcript goes
    overlay.ring([1, 1, 1, 1], "keep")               # full: the next-oldest does too
    overlay.state("acting")                          # full: and the next-oldest again
    proc.stdin.gate.set()
    overlay.stop()
    lines = [parse(line) for line in proc.stdin.lines]
    assert lines == [
        Ring([0, 0, 10, 10], "first"),
        *[Transcript(f"t{i}") for i in range(3, 65)],
        Ring([1, 1, 1, 1], "keep"),
        State("acting"),
        Quit(),
    ]


def test_a_full_queue_never_drops_an_answer():
    overlay, proc = started_with(GatedProcess())
    overlay.ring([0, 0, 10, 10], "first")
    assert proc.stdin.entered.wait(2.0)              # writer blocked: the queue is ours
    for i in range(client.QUEUE_MAX):
        overlay.transcript(f"t{i}")
    overlay.answer("Te contesto", 5)                 # full: a transcript goes, the answer stays
    proc.stdin.gate.set()
    overlay.stop()
    lines = [parse(line) for line in proc.stdin.lines]
    assert Answer("Te contesto", 5) in lines
    assert Transcript("t0") not in lines             # the cheapest line is the one that went


def test_stop_kills_a_helper_that_does_not_exit_in_time():
    overlay, proc = started_with(HangingProcess())
    start = time.monotonic()
    overlay.stop()
    assert time.monotonic() - start < 1.0
    assert proc.killed
    assert proc.timeout is not None and proc.timeout <= 1.0


def test_stop_does_not_wait_for_a_helper_that_stopped_reading():
    overlay, proc = started_with(HangingProcess(GateStdin()))
    overlay.ring([0, 0, 1, 1], "x")
    assert proc.stdin.entered.wait(2.0)              # the helper never reads again
    start = time.monotonic()
    overlay.stop()
    assert time.monotonic() - start < 1.0
    assert proc.killed


def test_null_overlay_does_nothing():
    overlay = NullOverlay()
    assert overlay.start() is False
    overlay.state("listening")
    overlay.transcript("hola")
    overlay.ring([1, 2, 3, 4])
    overlay.confirm("¿?", 3)
    overlay.answer("Listo.", 5)
    overlay.draw("circle", [1, 2, 3, 4], "acá")
    overlay.clear()
    overlay.stop()


def test_the_client_never_imports_the_window():
    code = ("import sys, desktop.overlay.client, desktop.overlay.protocol;"
            "assert 'AppKit' not in sys.modules;"
            "assert 'desktop.overlay.app' not in sys.modules")
    r = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
