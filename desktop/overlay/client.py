"""The runtime's half of the overlay: a JSON line writer that can never break the agent.

The overlay runs as its own process because AppKit wants the main thread and the runtime's
main thread is busy with audio. This module is what the runtime and `runtime/executor.py`
hold: `start` spawns the helper, every other method is a fire-and-forget line, and a helper
that died turns the client into a no-op instead of an exception. A drawing detail must
never stop a command the user asked for, so every write is best effort.

A helper that stops reading must not stall the agent either: callers only ever touch a
bounded queue, drained by a single daemon writer thread that owns the pipe. So an audio
loop, an action thread or an event-tap callback can never block on the pipe, and `stop`
finishes within a second whatever the helper does.

The process factory is injectable so tests drive a fake process instead of a window.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path

from .protocol import STATES, Answer, Clear, Confirm, Quit, Ring, State, Transcript

# The helper is always launched as a module of this repository, from the repository root so
# `overlay` is importable even when the runtime was started from somewhere else.
ARGV = ["-m", "desktop.overlay.app"]
ROOT = Path(__file__).resolve().parents[2]

QUEUE_MAX = 64              # messages a stalled helper may leave waiting before we coalesce
STOP_DEADLINE_S = 1.0       # a stuck helper is killed rather than allowed to outlive the agent

ProcessFactory = Callable[[list[str], str], subprocess.Popen]


def spawn_helper(argv: list[str], cwd: str) -> subprocess.Popen:
    """Start the helper on its own stdin pipe, with its output thrown away."""
    return subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )


def _quietly(call: Callable[[], object]) -> None:
    """A dying helper is not an error: every call on it is swallowed."""
    try:
        call()
    except Exception:
        pass


class Overlay:
    """A helper process (maybe absent); every method is safe to call at any time."""

    def __init__(self, process_factory: ProcessFactory | None = None) -> None:
        self._factory = process_factory or spawn_helper
        self._proc: subprocess.Popen | None = None
        self._cv = threading.Condition()        # guards the queue, the proc and the flags
        self._queue: deque = deque()
        self._closing = False
        self._writer: threading.Thread | None = None

    def start(self) -> bool:
        """Spawn the helper. False when it could not be started; that is not fatal either."""
        with self._cv:
            if self._proc is not None:
                return True
            self._closing = False
            self._queue.clear()
            try:
                proc = self._factory([sys.executable, *ARGV], str(ROOT))
            except Exception:                       # no display, no AppKit, helper missing
                self._proc = None
                return False
            self._proc = proc
            self._writer = threading.Thread(
                target=self._write_loop,
                args=(proc,),
                name="overlay-writer",
                daemon=True,
            )
            self._writer.start()
            return True

    def state(self, value: str) -> None:
        """Set the dot: idle, listening, thinking or acting."""
        if value in STATES:
            self._send(State(value))

    def transcript(self, text: str, lang: str = "") -> None:
        """Show what the user is saying right now."""
        if isinstance(text, str) and isinstance(lang, str):
            self._send(Transcript(text, lang))

    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> None:
        """Ring an accessibility frame for `ms`; frames use the top-left origin."""
        try:
            msg = Ring(frame, label, ms)
        except (TypeError, ValueError):
            return
        self._send(msg)

    def confirm(self, question: str, seconds: float) -> None:
        """Show the safety question with a countdown while the confirmer waits."""
        try:
            msg = Confirm(question, seconds)
        except (TypeError, ValueError):
            return
        self._send(msg)

    def answer(self, text: str, seconds: float = 8.0) -> None:
        """Show what the agent says back, above the pill, for `seconds`."""
        try:
            msg = Answer(text, seconds)
        except (TypeError, ValueError):
            return
        self._send(msg)

    def clear(self) -> None:
        """Take everything off the screen."""
        self._send(Clear())

    def draw(self, shape: str, frame: Sequence[float], text: str = "", ms: float | None = None) -> None:
        """The `draw` action line: a ring around the target, labelled with what it is."""
        self.ring(frame, label=text or shape, ms=1200 if ms is None else ms)

    def note(self, text: str, frame: Sequence[float] | None = None, ms: float | None = None) -> None:
        """The `note` action line: a short bubble, beside an element when it has a frame."""
        try:
            self.answer(text, seconds=8.0 if ms is None else ms / 1000.0)
        except (TypeError, ValueError):
            return

    def erase(self) -> None:
        """The `erase` action line: every mark and note goes away."""
        self.clear()

    def stop(self) -> None:
        """Ask the helper to quit and be gone within a second; never wait on the pipe.

        The writer thread does the pipe work, so this only sets a flag, queues `Quit` and
        waits for the process. A helper that ignores all of it is killed at the deadline:
        shutdown must not depend on a helper that stopped reading.
        """
        with self._cv:
            proc, self._proc = self._proc, None
            self._closing = True
            if proc is not None:
                self._queue.append(Quit())
            self._cv.notify_all()
        if proc is None:
            self._join_writer(0.0)
            return
        deadline = time.monotonic() + STOP_DEADLINE_S
        exited = False
        try:
            proc.wait(timeout=STOP_DEADLINE_S)
            exited = True
        except Exception:                           # a stuck helper is of no use to anybody
            pass
        if not exited:
            _quietly(proc.kill)
            return
        self._join_writer(max(0.0, deadline - time.monotonic()))

    # ------------------------------------------------------------- internals
    def _send(self, msg) -> None:
        """Queue one line; this never blocks, whatever the helper is doing."""
        with self._cv:
            if self._proc is None or self._closing:
                return
            if len(self._queue) >= QUEUE_MAX and not self._coalesce():
                return
            self._queue.append(msg)
            self._cv.notify()

    def _coalesce(self) -> bool:
        """Make room by dropping the oldest transcript or state; rings, answers and quits stay.

        Only the newest transcript and the newest state matter on screen, so an old one is
        always the cheapest thing to lose. If the queue holds none, the new message waits
        its turn instead of dropping something visible.
        """
        for index, queued in enumerate(self._queue):
            if isinstance(queued, (Transcript, State)):
                del self._queue[index]
                return True
        return False

    def _write_loop(self, proc) -> None:
        """The only thread that touches the pipe, so no caller can ever stall on it."""
        stdin = proc.stdin
        while True:
            with self._cv:
                while not self._queue and not self._closing:
                    self._cv.wait()
                if not self._queue:
                    return
                msg = self._queue.popleft()
            try:
                stdin.write(msg.to_json() + "\n")
                stdin.flush()
            except Exception:                       # broken pipe, closed file, dead process
                with self._cv:
                    self._proc = None
                    self._closing = True
                    self._queue.clear()
                    self._cv.notify_all()
                return
            if isinstance(msg, Quit):
                _quietly(stdin.close)
                return

    def _join_writer(self, timeout: float) -> None:
        """Wait a bounded moment for the writer to flush; it is a daemon either way."""
        writer = self._writer
        if writer is not None and writer.is_alive():
            writer.join(timeout)


class NullOverlay(Overlay):
    """The overlay without a screen: tests, the bench, and runs started with no overlay."""

    def __init__(self) -> None:
        pass

    def start(self) -> bool:
        return False

    def state(self, value: str) -> None:
        pass

    def transcript(self, text: str, lang: str = "") -> None:
        pass

    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> None:
        pass

    def confirm(self, question: str, seconds: float) -> None:
        pass

    def answer(self, text: str, seconds: float = 8.0) -> None:
        pass

    def clear(self) -> None:
        pass

    def draw(self, shape: str, frame: Sequence[float], text: str = "", ms: float | None = None) -> None:
        pass

    def note(self, text: str, frame: Sequence[float] | None = None, ms: float | None = None) -> None:
        pass

    def erase(self) -> None:
        pass

    def stop(self) -> None:
        pass
