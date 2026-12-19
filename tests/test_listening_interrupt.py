from __future__ import annotations

import pytest

from runtime.listening import listen


class FakePointing:
    def __init__(self) -> None:
        self.ended = 0

    def begin(self, origin) -> None:
        pass

    def hear(self, update) -> None:
        pass

    def end(self) -> None:
        self.ended += 1


class FakeStop:
    def clear(self) -> None:
        pass


class FakeExecutor:
    def __init__(self) -> None:
        self.stop = FakeStop()


class FakeReport:
    def __init__(self, transcript: str) -> None:
        self.transcript = transcript
        self.error = ""


class FakeLive:
    def __init__(self) -> None:
        self.measurement = None
        self.pre_snap = None
        self.pointing = FakePointing()
        self.ex = FakeExecutor()
        self.long_running = object()
        self.fired = False
        self.submitted = 0
        self.cancelled = 0
        self.finished: list[str] = []

    def start(self) -> None:
        pass

    def speech_started(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled += 1

    def notify(self, kind: str, **fields) -> None:
        pass

    def update(self, text: str, lang: str, quiet_ms: float, confidence: float, fresh: bool) -> None:
        pass

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        return False

    def finish(self, command: str, lang: str, t_end=None) -> FakeReport:
        self.finished.append(command)
        return FakeReport(command)


class FakeUpdate:
    def __init__(self, text: str) -> None:
        self.text = text
        self.lang = "es"
        self.words = []


class InterruptedFinalStream:
    def __init__(self) -> None:
        self.finishes = 0

    def feed(self, chunk) -> list:
        return []

    def finish(self) -> FakeUpdate:
        self.finishes += 1
        if self.finishes == 1:
            raise KeyboardInterrupt()
        return FakeUpdate("abrí notas")


class FakeBackend:
    def __init__(self, stream: InterruptedFinalStream) -> None:
        self._stream = stream

    def stream(self) -> InterruptedFinalStream:
        return self._stream


class ScriptEndpointer:
    quiet_ms, speech_end_time = 0.0, None
    in_speech = False

    def __init__(self, events: list[str]) -> None:
        self.events = iter(events)

    def feed(self, chunk) -> str | None:
        return next(self.events, None)

    def close(self) -> str:
        return "end"

    def reset(self) -> None:
        pass


def test_a_final_decode_interruption_cancels_once_without_retrying_or_executing():
    stream, live = InterruptedFinalStream(), FakeLive()
    backend = FakeBackend(stream)

    with pytest.raises(KeyboardInterrupt):
        list(listen([b"x", b"y"], backend, live, "es", once=True,
                    endpointer_factory=lambda: ScriptEndpointer(["start", "end"])))

    assert stream.finishes == 1
    assert live.finished == []
    assert live.cancelled == 1
    assert live.pointing.ended == 1


class FailingSource:
    def __init__(self, failure: BaseException) -> None:
        self.failure = failure
        self.step = 0

    def __iter__(self) -> FailingSource:
        return self

    def __next__(self) -> bytes:
        self.step += 1
        if self.step == 1:
            return b"x"
        raise self.failure


@pytest.mark.parametrize("failure", [KeyboardInterrupt(), GeneratorExit()], ids=["interrupt", "genexit"])
def test_a_source_interruption_abandons_the_utterance_without_finishing_its_stream(failure):
    stream, live = InterruptedFinalStream(), FakeLive()
    backend = FakeBackend(stream)

    with pytest.raises(type(failure)):
        list(listen(FailingSource(failure), backend, live, "es", once=True,
                    endpointer_factory=lambda: ScriptEndpointer(["start"])))

    assert stream.finishes == 0
    assert live.finished == []
    assert live.cancelled == 1
    assert live.pointing.ended == 1
