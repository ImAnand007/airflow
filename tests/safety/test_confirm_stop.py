import io
import threading
from types import SimpleNamespace

from runtime import server as server_module
from runtime import wire
from runtime.safety import Risk
from runtime.server import WireConfirmer


class Recorder:
    def __init__(self) -> None:
        self.records: list[object] = []
        self.requested = threading.Event()

    def send(self, record: object) -> None:
        self.records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            self.requested.set()

    def requests(self) -> list[wire.ConfirmRequest]:
        return [record for record in self.records if isinstance(record, wire.ConfirmRequest)]

    def closed(self) -> list[wire.ConfirmClosed]:
        return [record for record in self.records if isinstance(record, wire.ConfirmClosed)]


class FakeFlag:
    def __init__(self) -> None:
        self._event = threading.Event()

    def set(self) -> None:
        self._event.set()

    def clear(self) -> None:
        self._event.clear()

    def is_set(self) -> bool:
        return self._event.is_set()


class ReplyingWriter(io.StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.confirmer: WireConfirmer | None = None

    def write(self, text: str) -> int:
        written = super().write(text)
        for line in text.splitlines():
            record = wire.decode(line)
            if isinstance(record, wire.ConfirmRequest) and self.confirmer is not None:
                self.confirmer.deliver(record.id, True)
        return written


def _ask_in_thread(confirmer: WireConfirmer, answers: list[bool]) -> threading.Thread:
    def run() -> None:
        answers.append(confirmer.ask("Delete the note?", Risk("delete", "note"), "en"))

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def _settings() -> SimpleNamespace:
    return SimpleNamespace(read=lambda: wire.Settings())


def test_a_stopped_service_sends_no_request_and_refuses_the_confirmation() -> None:
    recorder = Recorder()
    confirmer = WireConfirmer(recorder.send, timeout=2.0, is_stopped=lambda: True)

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is False
    assert recorder.records == []


def test_a_stop_before_sending_sends_no_request() -> None:
    recorder = Recorder()
    checks = 0

    def is_stopped() -> bool:
        nonlocal checks
        checks += 1
        return checks > 1

    confirmer = WireConfirmer(recorder.send, timeout=2.0, is_stopped=is_stopped)

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is False
    assert recorder.records == []


def test_a_stop_while_waiting_cancels_the_confirmation_promptly() -> None:
    recorder = Recorder()
    stop_flag = FakeFlag()
    confirmer = WireConfirmer(recorder.send, timeout=30.0, is_stopped=stop_flag.is_set)
    answers: list[bool] = []
    thread = _ask_in_thread(confirmer, answers)

    assert recorder.requested.wait(2.0)
    request = recorder.requests()[0]
    stop_flag.set()
    thread.join(1.0)

    assert not thread.is_alive()
    assert answers == [False]
    assert recorder.closed() == [wire.ConfirmClosed(request.id, "cancelled")]


def test_a_stop_after_a_reply_denies_the_confirmation() -> None:
    records: list[object] = []
    stop_flag = FakeFlag()
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)
            stop_flag.set()

    confirmer = WireConfirmer(send, timeout=2.0, is_stopped=stop_flag.is_set)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is False
    assert records[1:] == [wire.ConfirmClosed(request.id, "cancelled")]


def test_a_stop_predicate_error_before_registering_sends_no_request() -> None:
    recorder = Recorder()

    def is_stopped() -> bool:
        raise RuntimeError("stop state unavailable")

    confirmer = WireConfirmer(recorder.send, timeout=2.0, is_stopped=is_stopped)

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is False
    assert recorder.records == []


def test_a_stop_predicate_error_before_sending_sends_no_request() -> None:
    recorder = Recorder()
    checks = 0

    def is_stopped() -> bool:
        nonlocal checks
        checks += 1
        if checks == 1:
            return False
        raise RuntimeError("stop state unavailable")

    confirmer = WireConfirmer(recorder.send, timeout=2.0, is_stopped=is_stopped)

    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is False
    assert recorder.records == []


def test_a_stop_predicate_error_while_waiting_cancels_the_confirmation() -> None:
    recorder = Recorder()

    def is_stopped() -> bool:
        if recorder.requested.is_set():
            raise RuntimeError("stop state unavailable")
        return False

    confirmer = WireConfirmer(recorder.send, timeout=2.0, is_stopped=is_stopped)
    answers: list[bool] = []
    thread = _ask_in_thread(confirmer, answers)
    thread.join(1.0)

    requests = recorder.requests()
    assert not thread.is_alive()
    assert len(requests) == 1
    assert answers == [False]
    assert recorder.closed() == [wire.ConfirmClosed(requests[0].id, "cancelled")]


def test_a_stop_predicate_error_after_a_reply_denies_the_confirmation() -> None:
    records: list[object] = []
    requested = threading.Event()
    confirmer: WireConfirmer

    def is_stopped() -> bool:
        if requested.is_set():
            raise RuntimeError("stop state unavailable")
        return False

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            requested.set()
            confirmer.deliver(record.id, True)

    confirmer = WireConfirmer(send, timeout=2.0, is_stopped=is_stopped)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is False
    assert records[1:] == [wire.ConfirmClosed(request.id, "cancelled")]


def test_server_binds_the_stop_predicate_to_the_current_service_flag() -> None:
    writer = io.StringIO()
    server = server_module.Server(lambda **_: SimpleNamespace(), [], writer, settings=_settings(), confirm_timeout=30.0)
    stop_flag = FakeFlag()
    server._service = SimpleNamespace(stop_flag=stop_flag)
    stop_flag.set()

    accepted = server._confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is False
    assert writer.getvalue() == ""


def test_server_confirmation_works_with_a_service_without_a_stop_flag() -> None:
    writer = ReplyingWriter()
    server = server_module.Server(lambda **_: SimpleNamespace(), [], writer, settings=_settings(), confirm_timeout=30.0)
    writer.confirmer = server._confirmer
    server._service = SimpleNamespace()

    accepted = server._confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    assert accepted is True
    records = [wire.decode(line) for line in writer.getvalue().splitlines() if line]
    assert isinstance(records[0], wire.ConfirmRequest)
    assert records[1:] == [wire.ConfirmClosed(records[0].id, "answered")]
