import threading

import pytest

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


def _ask_in_thread(confirmer: WireConfirmer, answers: list[bool]) -> threading.Thread:
    def run() -> None:
        answers.append(confirmer.ask("Delete the note?", Risk("delete", "note"), "en"))

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def test_a_second_confirmation_is_refused_while_one_is_pending() -> None:
    recorder = Recorder()
    confirmer = WireConfirmer(recorder.send, timeout=2.0)
    answers: list[bool] = []
    thread = _ask_in_thread(confirmer, answers)

    assert recorder.requested.wait(2.0)
    second = confirmer.ask("Send the message?", Risk("send", "message"), "en")

    assert second is False
    assert len(recorder.requests()) == 1

    confirmer.deliver(recorder.requests()[0].id, True)
    thread.join(2.0)

    assert not thread.is_alive()
    assert answers == [True]


@pytest.mark.parametrize(
    ("first", "duplicate", "expected"),
    [(True, False, True), (False, True, False)],
)
def test_the_first_answer_wins_and_duplicates_are_ignored(
    first: bool, duplicate: bool, expected: bool
) -> None:
    records: list[object] = []
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, first)
            confirmer.deliver(record.id, duplicate)

    confirmer = WireConfirmer(send, timeout=2.0)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is expected
    assert records[1:] == [wire.ConfirmClosed(request.id, "answered")]


def test_cancel_pending_cancels_the_waiting_confirmation() -> None:
    recorder = Recorder()
    confirmer = WireConfirmer(recorder.send, timeout=2.0)
    answers: list[bool] = []
    thread = _ask_in_thread(confirmer, answers)

    assert recorder.requested.wait(2.0)
    request = recorder.requests()[0]
    confirmer.cancel_pending()
    confirmer.deliver(request.id, True)
    thread.join(2.0)

    assert not thread.is_alive()
    assert answers == [False]
    assert recorder.closed() == [wire.ConfirmClosed(request.id, "cancelled")]


def test_cancel_pending_inside_send_does_not_deadlock() -> None:
    records: list[object] = []
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.cancel_pending()
            confirmer.deliver(record.id, True)

    confirmer = WireConfirmer(send, timeout=2.0)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is False
    assert records[1:] == [wire.ConfirmClosed(request.id, "cancelled")]


def test_cancel_pending_denies_even_after_a_synchronous_answer() -> None:
    records: list[object] = []
    confirmer: WireConfirmer

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)
            confirmer.cancel_pending()

    confirmer = WireConfirmer(send, timeout=2.0)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    request = records[0]
    assert accepted is False
    assert records[1:] == [wire.ConfirmClosed(request.id, "cancelled")]


def test_cancel_pending_does_not_wait_for_a_blocked_send() -> None:
    records: list[object] = []
    sending = threading.Event()
    release = threading.Event()

    def send(record: object) -> None:
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            sending.set()
            assert release.wait(2.0)

    confirmer = WireConfirmer(send, timeout=2.0)
    answers: list[bool] = []
    thread = _ask_in_thread(confirmer, answers)

    assert sending.wait(2.0)
    confirmer.cancel_pending()
    release.set()
    thread.join(2.0)

    assert not thread.is_alive()
    assert answers == [False]
    assert records[1:] == [wire.ConfirmClosed(records[0].id, "cancelled")]


def test_an_answer_after_timeout_never_authorizes() -> None:
    recorder = Recorder()
    confirmer = WireConfirmer(recorder.send, timeout=0.05)
    accepted = confirmer.ask("Delete the note?", Risk("delete", "note"), "en")
    request = recorder.requests()[0]

    confirmer.deliver(request.id, True)

    assert accepted is False
    assert recorder.closed() == [wire.ConfirmClosed(request.id, "timeout")]


def test_a_failing_send_clears_the_pending_confirmation() -> None:
    records: list[object] = []
    should_fail = True
    confirmer: WireConfirmer

    def send(record: object) -> None:
        nonlocal should_fail
        if isinstance(record, wire.ConfirmRequest) and should_fail:
            should_fail = False
            raise RuntimeError("the client is gone")
        records.append(record)
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)

    confirmer = WireConfirmer(send, timeout=2.0)
    with pytest.raises(RuntimeError):
        confirmer.ask("Delete the note?", Risk("delete", "note"), "en")

    accepted = confirmer.ask("Send the message?", Risk("send", "message"), "en")

    assert accepted is True
    assert len([record for record in records if isinstance(record, wire.ConfirmRequest)]) == 1
