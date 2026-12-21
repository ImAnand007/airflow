"""How much memory the models are allowed to keep beyond their own weights (data/fast.yaml: memory).

MLX keeps the buffers it has freed in a reserve, to hand them out again without asking the
system. Left alone that reserve grows to about the size of the largest computation: measured on
the selector (17 Dec 2026, M3 Pro), 816 MB on top of 722 MB in use. Capped at 128 MB the process
holds 1190 MB instead of 1969 MB, and a decision takes 295 ms instead of 289 ms (a 300-token
prompt and 12 tokens out, median of 8): the same, within noise.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

_DONE = False
IDLE_RELEASE_S = 600.0          # the shipped silence after which the always-loaded models are let go


class IdleRelease:
    """Let a thing go once it has been idle for `after_s`, and take it back on the next touch.

    The timer and the clock are injected so tests drive the countdown without sleeping. A touch
    restarts the countdown; a fire that lost the race to a touch does nothing. `after_s` of zero
    or less means the thing is never let go.
    """

    def __init__(self, release: Callable[[], None], after_s: float,
                 timer: Callable[[float, Callable[[], None]], threading.Timer] = threading.Timer,
                 clock: Callable[[], float] = time.monotonic):
        self._release = release
        self._after_s = float(after_s)
        self._timer_factory = timer
        self._clock = clock
        self._lock = threading.Lock()
        self._timer = None
        self._touched_at: float | None = None
        self._is_idle = False

    def touch(self) -> None:
        """The thing was just used: restart the countdown."""
        with self._lock:
            self._is_idle = True
            self._stop()
            self._arm()

    def cancel(self) -> None:
        """Stop the countdown until the next touch."""
        with self._lock:
            self._is_idle = False
            self._stop()

    def configure(self, after_s: float) -> None:
        """Apply a new idle timeout without arming during a command."""
        with self._lock:
            self._stop()
            self._after_s = float(after_s)
            if self._is_idle:
                self._arm()

    def _arm(self) -> None:
        if self._after_s <= 0:
            return
        self._touched_at = self._clock()
        timer = self._timer_factory(self._after_s, self._fire)
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._touched_at = None

    def _fire(self) -> None:
        with self._lock:
            if self._touched_at is None or self._clock() - self._touched_at < self._after_s:
                return
            self._timer = None
            self._touched_at = None
        self._release()


def settings() -> dict:
    from .fast import config
    return config().get("memory") or {}


def tune_mlx() -> None:
    """Cap MLX's reserve of freed buffers. Called by everything that loads an MLX model; the
    setting is one for the whole process, so it is applied once."""
    global _DONE
    if _DONE:
        return
    _DONE = True
    try:
        import mlx.core as mx
        megabytes = int(settings().get("mlx_cache_mb", 128))
        if megabytes >= 0:
            mx.set_cache_limit(megabytes * 1024 * 1024)
    except Exception:  # noqa: BLE001  a missing MLX or an old one never keeps a model from loading
        pass


def prefilter_device() -> str:
    """Where the prefilter's small encoder runs. On the processor it holds 311 MB; on the Mac's
    graphics processor 1445 MB, for the same answers at the same speed (200 labels in 80 ms
    against 55 ms, done while the user is still speaking; a command in 6.5 ms against 8.7 ms)."""
    return str(settings().get("prefilter_device", "cpu"))


def idle_release_seconds() -> float:
    """How long the always-loaded models are kept after the last command (data/fast.yaml: memory);
    zero when the person chose to keep them loaded."""
    from . import preferences
    if not preferences.idle_release():
        return 0.0

    return float(settings().get("idle_release_s", IDLE_RELEASE_S))


def apply_idle_release(service: object, enabled: bool) -> None:
    """Apply the saved idle choice to an already built service."""
    release = getattr(service, "_idle_release", None)
    if release is not None:
        seconds = float(settings().get("idle_release_s", IDLE_RELEASE_S)) if enabled else 0.0
        release.configure(seconds)


def concurrent_loads_allowed() -> bool:
    """Whether the models a start needs may be loaded at the same time."""
    from . import capacity

    return capacity.settings().concurrent_loads
