from types import SimpleNamespace

from runtime.service import Service


class UnreadableSecureService(Service):
    @staticmethod
    def _secure() -> bool:
        raise OSError("the secure input probe is unavailable")


class RecordingStore:
    def __init__(self) -> None:
        self.failures: list[object] = []

    def is_changed_on_disk(self) -> bool:
        return False

    def record(self, failure) -> None:
        self.failures.append(failure)


def test_a_failed_secure_input_probe_keeps_a_failure_report_private(monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service = UnreadableSecureService(overlay=False)
    store = RecordingStore()
    service.lessons = store
    report = SimpleNamespace(lang="es", error="", refused=False, answer="", private=False,
                             actions=[{"line": "press #1", "status": "failed"}])

    service._record_lesson(report)

    assert store.failures == []


class FailingListener(Service):
    def _listen(self, source, once) -> None:
        raise RuntimeError("the spoken secret was tucan42")


def test_a_failed_listener_reports_only_the_exception_type_without_its_message() -> None:
    events: list[tuple[str, dict]] = []
    service = FailingListener(overlay=False, on_event=lambda kind, data: events.append((kind, dict(data))))

    service.start()
    thread = service._thread
    assert thread is not None
    thread.join(5)

    error_messages = [data["message"] for kind, data in events if kind == "error"]
    assert error_messages == ["RuntimeError"]
