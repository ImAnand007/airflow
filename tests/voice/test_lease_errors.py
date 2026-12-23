from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.command_owner import CommandOwner
from runtime.listening import listen
from runtime.phase import LongPhase
from tests.support.live_audio import Key, Script, Speech, WakeWord


class RecordingStop:
    def __init__(self, initially_set: bool = False, clear_error: Exception | None = None) -> None:
        self._is_set = initially_set
        self._clear_error = clear_error
        self.clears = 0

    def set(self) -> None:
        self._is_set = True

    def clear(self) -> None:
        self.clears += 1
        if self._clear_error is not None:
            raise self._clear_error
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set


class FakePointing:
    def __init__(self) -> None:
        self.begins = 0
        self.ends = 0
        self.hears = 0
        self.begin_error: Exception | None = None
        self.end_error: Exception | None = None

    def begin(self, origin: object) -> None:
        self.begins += 1
        if self.begin_error is not None:
            raise self.begin_error

    def hear(self, update: object) -> None:
        self.hears += 1

    def end(self) -> None:
        self.ends += 1
        if self.end_error is not None:
            raise self.end_error


class FakeLive:
    def __init__(self, initially_set: bool = False) -> None:
        self.owner = CommandOwner()
        self.command_owner = self.owner
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.ex = SimpleNamespace(stop=RecordingStop(initially_set))
        self.long_running = LongPhase()
        self.fired = False
        self.submitted = 0
        self.starts = 0
        self.cancelled = 0
        self.updates: list[str] = []
        self.finished: list[str] = []
        self.notified: list[tuple[str, dict[str, object]]] = []
        self.start_error: Exception | None = None
        self.finish_error: Exception | None = None
        self.cancel_error: Exception | None = None

    def start(self) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.starts += 1

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        if self.cancel_error is not None:
            raise self.cancel_error
        self.cancelled += 1

    def notify(self, kind: str, **fields: object) -> None:
        self.notified.append((kind, fields))

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        self.updates.append(text)

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> SimpleNamespace:
        if self.finish_error is not None:
            raise self.finish_error
        self.finished.append(command)
        return SimpleNamespace(transcript=command, error="")


class FailingSource:
    def __init__(self) -> None:
        self.step = 0

    def __iter__(self) -> FailingSource:
        return self

    def __next__(self) -> bytes:
        self.step += 1
        if self.step == 1:
            return b"a"
        raise GeneratorExit()


def is_free(owner: CommandOwner) -> bool:
    probe = object()
    if not owner.try_acquire(probe):
        return False
    owner.release(probe)
    return True


def run_voice(live: FakeLive, final: str = "abrí notas", activation=None, partials: tuple[str, ...] = (),
              events: list[str | None] | None = None, chunks: list[bytes] | None = None) -> list:
    return list(listen(chunks or [b"a", b"b", b"c"], Speech(list(partials), final), live, "es", once=True,
                       activation=activation, endpointer_factory=lambda: Script(events or ["start", None, "end"])))


def test_pointing_begin_failure_during_acquire_releases_voice_ownership():
    live = FakeLive()
    live.pointing.begin_error = RuntimeError("begin failed")

    with pytest.raises(RuntimeError, match="begin failed"):
        run_voice(live)

    assert is_free(live.owner) and live.starts == 0 and live.cancelled == 0
    assert live.ex.stop.clears == 0


def test_pointing_begin_failure_when_the_stream_starts_releases_voice_ownership():
    live = FakeLive()
    live.pointing.begin_error = RuntimeError("begin failed")

    with pytest.raises(RuntimeError, match="begin failed"):
        run_voice(live, activation=Key([True, True, False]))

    assert live.starts == 1 and live.cancelled == 1 and is_free(live.owner)
    assert live.pointing.ends == 0


def test_clearing_stop_failure_releases_voice_ownership_without_starting_or_canceling():
    live = FakeLive()
    live.ex.stop = RecordingStop(initially_set=True, clear_error=RuntimeError("clear failed"))

    with pytest.raises(RuntimeError, match="clear failed"):
        run_voice(live, activation=Key([True, False]), events=[None, None], chunks=[b"a", b"b"])

    assert live.ex.stop.clears == 1 and is_free(live.owner)
    assert live.starts == 0 and live.cancelled == 0
    assert live.pointing.begins == 0 and live.pointing.ends == 0


def test_pointing_end_failure_propagates_while_releasing_ownership():
    live = FakeLive()
    live.pointing.end_error = RuntimeError("end failed")

    with pytest.raises(RuntimeError, match="end failed"):
        run_voice(live)

    assert live.finished == ["abrí notas"] and is_free(live.owner)


def test_a_start_failure_is_told_and_not_masked_by_cleanup_errors_which_stop_all_that_acts():
    live = FakeLive()
    live.start_error = RuntimeError("start failed")
    live.cancel_error = RuntimeError("cancel failed")
    live.pointing.end_error = RuntimeError("end failed")

    assert run_voice(live) == []

    assert [fields["message"] for kind, fields in live.notified if kind == "error"] == ["RuntimeError: start failed"]
    assert live.pointing.ends == 1 and is_free(live.owner)
    assert live.ex.stop.is_set()


def test_a_source_interruption_is_not_masked_by_a_pointing_end_failure():
    live = FakeLive()
    live.pointing.end_error = RuntimeError("end failed")

    with pytest.raises(GeneratorExit):
        list(listen(FailingSource(), Speech([], "abrí notas"), live, "es", once=True,
                    endpointer_factory=lambda: Script(["start", None])))

    assert live.cancelled == 1 and live.pointing.ends == 1 and is_free(live.owner)


def test_a_rejected_busy_hold_leaves_the_owned_live_untouched():
    live = FakeLive()
    typed = object()
    assert live.command_owner.try_acquire(typed)

    reports = run_voice(live, activation=Key([True, False]), events=[None, None], chunks=[b"a", b"b"])

    assert reports == [] and live.starts == 0 and live.cancelled == 0
    assert live.updates == [] and live.notified == [] and live.finished == []
    assert live.ex.stop.clears == 0 and live.pointing.begins == 0 and live.pointing.ends == 0
    assert not is_free(live.command_owner)

    live.command_owner.release(typed)
    assert is_free(live.command_owner)


def test_a_genuine_active_hold_release_still_stops_the_live_command():
    live = FakeLive()

    reports = run_voice(live, activation=Key([True, False]), events=[None, None], chunks=[b"a", b"b"])

    assert reports == [] and live.starts == 1 and live.cancelled == 1
    assert live.pointing.begins == 0 and live.pointing.ends == 0
    assert is_free(live.owner)


def test_wake_without_acceptance_never_starts_pointing_without_an_owner():
    live = FakeLive()
    del live.command_owner

    reports = run_voice(live, activation=WakeWord())

    assert reports == [] and live.starts == 0
    assert live.pointing.begins == 0 and live.pointing.ends == 0
