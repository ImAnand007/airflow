from collections.abc import Callable

from transcription import whisper


class ManualTimer:
    def __init__(self, delay: float, callback: Callable[[], None]) -> None:
        self.delay = delay
        self.callback = callback
        self.daemon = False
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True


def test_delayed_idle_callback_cannot_release_a_reused_model() -> None:
    timers: list[ManualTimer] = []
    releases: list[str] = []

    def schedule(delay: float, callback: Callable[[], None]) -> ManualTimer:
        timer = ManualTimer(delay, callback)
        timers.append(timer)
        return timer

    for name in ("previous", "current"):
        whisper._release_later(schedule, lambda model=name: releases.append(model) or True)

    assert timers[0].cancelled and timers[1].started
    timers[0].callback()
    assert releases == []
    timers[1].callback()
    timers[1].callback()
    assert releases == ["current"]
