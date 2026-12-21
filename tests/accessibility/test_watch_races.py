from __future__ import annotations

from runtime import ready, screencache


class LosingObserver:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.heard = 0
        self.last_at = 0.0
        self.loss = []

    def start(self) -> bool:
        return True

    def stop(self) -> None:
        pass

    def on_notification(self, listener) -> None:
        pass

    def on_loss(self, listener) -> None:
        self.loss.append(listener)

    def lose(self) -> None:
        for listener in self.loss:
            listener()


class LosingWatch(screencache.Watch):
    def _start_observer(self) -> bool:
        started = super()._start_observer()
        self._observer.lose()
        return started


class Stream:
    def start(self) -> bool:
        return True

    def stop(self) -> None:
        pass


def make_stream(pid: int, names: tuple[str, ...], on_notification, on_loss) -> Stream:
    return Stream()


def test_observer_loss_during_startup_leaves_the_watch_deaf() -> None:
    observer = LosingObserver(1)
    watch = LosingWatch(1, make_observer=lambda pid: observer)

    assert watch.alive is False


def test_settle_uses_the_condition_wait_instead_of_sleep_polling() -> None:
    watch = screencache.Watch(1, make_observer=lambda pid: ready.Observer(pid, make_stream=make_stream))
    sleeps: list[float] = []

    said = watch.settle(watch.mark(), first_s=0.05, quiet_s=0.02, timeout_s=0.2,
                        sleep=sleeps.append)

    assert said == screencache.SILENT
    assert sleeps == []
