from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.command_owner import CommandOwner
from runtime.listening import listen
from runtime.phase import LongPhase
from tests.support.live_audio import Key, Script, Speech, WakeWord
from tests.support.live_fakes import make


class RecordingStop:
    def __init__(self, owner: CommandOwner, initially_set: bool = False) -> None:
        self._owner = owner
        self._is_set = initially_set
        self.clears = 0
        self.clear_when_owned = False

    def set(self) -> None:
        self._is_set = True

    def clear(self) -> None:
        self.clears += 1
        self.clear_when_owned = not is_free(self._owner)
        self._is_set = False

    def is_set(self) -> bool:
        return self._is_set


class FakePointing:
    def __init__(self) -> None:
        self.begins = 0
        self.ends = 0
        self.hears = 0

    def begin(self, origin: object) -> None:
        self.begins += 1

    def hear(self, update: object) -> None:
        self.hears += 1

    def end(self) -> None:
        self.ends += 1


class FakeLive:
    def __init__(self, initially_set: bool = False) -> None:
        self.owner = CommandOwner()
        self.command_owner = self.owner
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.ex = SimpleNamespace(stop=RecordingStop(self.owner, initially_set))
        self.long_running = LongPhase()
        self.fired = False
        self.submitted = 0
        self.starts = 0
        self.cancelled = 0
        self.updates: list[str] = []
        self.finished: list[str] = []
        self.start_error: Exception | None = None
        self.finish_error: Exception | None = None
        self.cancel_error: Exception | None = None
        self.free_at_start = True
        self.free_at_finish = True
        self.stop_after_start = False

    def start(self) -> None:
        self.free_at_start = is_free(self.owner)
        if self.start_error is not None:
            raise self.start_error
        self.starts += 1
        if self.stop_after_start:
            self.ex.stop.set()

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        if self.cancel_error is not None:
            raise self.cancel_error
        self.cancelled += 1

    def notify(self, kind: str, **fields: object) -> None:
        pass

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        self.updates.append(text)

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end: float | None = None) -> SimpleNamespace:
        self.free_at_finish = is_free(self.owner)
        if self.finish_error is not None:
            raise self.finish_error
        self.finished.append(command)
        return SimpleNamespace(transcript=command, error="")


class FailingSource:
    def __init__(self, failure: BaseException) -> None:
        self.failure = failure
        self.step = 0

    def __iter__(self) -> FailingSource:
        return self

    def __next__(self) -> bytes:
        self.step += 1
        if self.step == 1:
            return b"a"
        raise self.failure


def is_free(owner: CommandOwner) -> bool:
    probe = object()
    acquired = owner.try_acquire(probe)
    if acquired:
        owner.release(probe)
    return acquired


def run_voice(live: FakeLive, final: str = "abrí notas", activation=None, partials: tuple[str, ...] = (),
              events: list[str | None] | None = None, chunks: list[bytes] | None = None):
    return list(listen(chunks or [b"a", b"b", b"c"], Speech(list(partials), final), live, "es", once=True,
                       activation=activation, endpointer_factory=lambda: Script(events or ["start", None, "end"])))


def test_a_command_owner_grants_one_token_until_its_owner_releases_it():
    owner = CommandOwner()
    first, second = object(), object()

    assert owner.try_acquire(first)
    assert owner.try_acquire(first)
    assert not owner.try_acquire(second)

    owner.release(second)
    assert not is_free(owner)

    owner.release(first)
    assert is_free(owner)


def test_command_owners_are_independent_per_live():
    first, second = CommandOwner(), CommandOwner()
    token = object()

    assert first.try_acquire(token) and second.try_acquire(token)
    first.release(token)

    assert is_free(first) and not is_free(second)
    second.release(token)


def test_live_command_exposes_its_own_command_owner():
    first, _, _ = make({})
    second, _, _ = make({})

    try:
        assert isinstance(first.command_owner, CommandOwner)
        assert isinstance(second.command_owner, CommandOwner)
        assert first.command_owner is not second.command_owner
    finally:
        first.close()
        second.close()


def test_voice_acquires_before_clearing_stop_and_starting_and_releases_after_finish():
    live = FakeLive(initially_set=True)

    reports = run_voice(live)

    assert [report.transcript for report in reports] == ["abrí notas"]
    assert live.starts == 1 and live.ex.stop.clears == 1
    assert live.ex.stop.clear_when_owned and not live.free_at_start
    assert not live.free_at_finish and is_free(live.command_owner)
    assert live.pointing.begins == 1 and live.pointing.ends == 1
    assert live.cancelled == 0 and live.finished == ["abrí notas"]


def test_voice_does_not_touch_a_live_owned_by_a_typed_command():
    live = FakeLive()
    typed = object()
    assert live.command_owner.try_acquire(typed)

    reports = run_voice(live)

    assert reports == []
    assert live.starts == 0 and live.ex.stop.clears == 0
    assert live.pointing.begins == 0 and live.pointing.ends == 0
    assert live.cancelled == 0 and live.finished == [] and live.updates == []
    assert not is_free(live.command_owner)


def test_a_busy_live_accepts_the_next_voice_command_after_the_typed_release():
    live = FakeLive()
    typed = object()
    assert live.command_owner.try_acquire(typed)

    assert run_voice(live, "che abrí notas", activation=WakeWord(), partials=("che",)) == []
    live.command_owner.release(typed)
    reports = run_voice(live, "che abrí notas", activation=WakeWord(), partials=("che",))

    assert [report.transcript for report in reports] == ["abrí notas"]
    assert live.starts == 1 and live.pointing.begins == 1 and live.pointing.ends == 1
    assert is_free(live.command_owner)


def test_wake_voice_acquires_only_when_the_wake_phrase_is_heard():
    live = FakeLive()

    reports = run_voice(live, "che abrí notas", activation=WakeWord(), partials=("che",))

    assert [report.transcript for report in reports] == ["abrí notas"]
    assert live.starts == 1 and live.pointing.begins == 1 and live.pointing.ends == 1
    assert not live.free_at_start and is_free(live.command_owner)


def test_voice_without_the_wake_phrase_never_takes_ownership():
    live = FakeLive()

    reports = run_voice(live, "abrí notas", activation=WakeWord())

    assert reports == [] and live.starts == 0
    assert live.pointing.begins == 0 and live.pointing.ends == 0
    assert is_free(live.command_owner)


@pytest.mark.parametrize("error_field", ["start_error", "finish_error"])
def test_voice_releases_ownership_when_start_or_finish_fails(error_field):
    live = FakeLive()
    setattr(live, error_field, RuntimeError("failed"))

    if error_field == "start_error":
        with pytest.raises(RuntimeError):
            run_voice(live)
    else:
        assert run_voice(live) == []

    assert live.cancelled == 1 and live.pointing.ends == 1
    assert is_free(live.command_owner)


def test_voice_releases_ownership_when_canceling_after_a_failed_start_raises():
    live = FakeLive()
    live.stop_after_start = True
    live.cancel_error = RuntimeError("cancel")

    with pytest.raises(RuntimeError):
        run_voice(live)

    assert live.starts == 1 and live.pointing.ends == 1
    assert is_free(live.command_owner)


def test_a_source_interruption_releases_ownership_and_ends_pointing():
    live = FakeLive()

    with pytest.raises(GeneratorExit):
        list(listen(FailingSource(GeneratorExit()), Speech([], "abrí notas"), live, "es", once=True,
                    endpointer_factory=lambda: Script(["start", None])))

    assert live.cancelled == 1 and live.pointing.begins == 1 and live.pointing.ends == 1
    assert is_free(live.command_owner)


def test_a_held_key_released_without_speech_releases_ownership():
    live = FakeLive()

    reports = run_voice(live, activation=Key([True, False]), events=[None, None], chunks=[b"a", b"b"])

    assert reports == [] and live.starts == 1 and live.cancelled == 1
    assert live.pointing.begins == 0 and live.pointing.ends == 0
    assert is_free(live.command_owner)


def test_a_fake_live_without_command_owner_keeps_the_existing_voice_path():
    live = FakeLive()
    del live.command_owner

    reports = run_voice(live, "che abrí notas", activation=WakeWord(), partials=("che",))

    assert [report.transcript for report in reports] == ["abrí notas"]
    assert live.starts == 1 and live.pointing.begins == 1 and live.pointing.ends == 1
    assert live.finished == ["abrí notas"]
