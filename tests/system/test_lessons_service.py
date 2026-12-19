"""The service records a lesson from a failed command only while lessons are on, and never from a
private, secure or unknown place."""
from types import SimpleNamespace

from runtime import lessonsstore
from runtime.service import Service


def report(**fields):
    base = dict(lang="es", error="", refused=False, actions=[], answer="", private=False)
    base.update(fields)

    return SimpleNamespace(**base)


class FakeService(Service):
    """A service whose secure-input check never asks the Mac, so a test stays on fakes."""

    @staticmethod
    def _secure() -> bool:
        return False


class SecuredService(FakeService):
    """A service that believes a password field holds the keyboard."""

    @staticmethod
    def _secure() -> bool:
        return True


def service_with(tmp_path) -> tuple[Service, lessonsstore.LessonStore]:
    service = FakeService(overlay=False)
    store = lessonsstore.LessonStore(str(tmp_path / "lessons.json"))
    service.lessons = store

    return service, store


class BrokenStoreService(FakeService):
    """A service whose lesson templates cannot be read, as a malformed data/lessons.yaml would be."""

    def _lesson_store(self) -> lessonsstore.LessonStore:
        raise ValueError("data/lessons.yaml is malformed")


class FailingStore:
    """A store whose file cannot be written, as a full disk would be."""

    def is_changed_on_disk(self) -> bool:
        return False

    def record(self, failure) -> None:
        raise OSError("the disk is full")


def test_lessons_are_off_by_default_and_nothing_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "0")
    service, store = service_with(tmp_path)

    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert store.items() == []


def test_a_failed_command_is_recorded_when_lessons_are_on(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service, store = service_with(tmp_path)

    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert [lesson.code for lesson in store.items()] == ["action_failed"]


def test_a_successful_command_records_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service, store = service_with(tmp_path)

    service._record_lesson(report(answer="listo"))

    assert store.items() == []


def test_a_failure_from_a_private_place_is_not_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service, store = service_with(tmp_path)

    service._record_lesson(report(private=True, actions=[{"line": "press #1", "status": "failed"}]))

    assert store.items() == []


def test_a_failure_from_a_secure_field_is_not_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service = SecuredService(overlay=False)
    service.lessons = lessonsstore.LessonStore(str(tmp_path / "lessons.json"))

    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert service.lessons.items() == []


def test_a_failure_from_an_unknown_place_is_not_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service, store = service_with(tmp_path)
    unknown = SimpleNamespace(lang="es", error="", refused=False, answer="",
                              actions=[{"line": "press #1", "status": "failed"}])

    service._record_lesson(unknown)

    assert store.items() == []


def test_a_lesson_whose_templates_cannot_be_read_does_not_stop_the_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service = BrokenStoreService(overlay=False)

    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert service.lessons is None


def test_a_store_that_cannot_write_drops_a_state_that_cannot_be_trusted(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service = FakeService(overlay=False)
    service.lessons = FailingStore()

    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert service.lessons is None


def test_turning_lessons_off_drops_the_store_that_was_built(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    service, _ = service_with(tmp_path)
    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))
    assert service.lessons is not None

    monkeypatch.setenv("FREEFALL_LESSONS", "0")
    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    assert service.lessons is None


def test_a_lesson_cleared_elsewhere_is_not_brought_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_LESSONS", "1")
    path = tmp_path / "lessons.json"
    monkeypatch.setenv("FREEFALL_LESSONS_FILE", str(path))
    service = FakeService(overlay=False)
    service.lessons = lessonsstore.LessonStore(str(path))
    service._record_lesson(report(actions=[{"line": "press #1", "status": "failed"}]))

    lessonsstore.LessonStore(str(path)).clear()

    service._record_lesson(report(actions=[{"line": "press #1", "status": "stale"}]))
    assert [lesson.code for lesson in service.lessons.items()] == ["action_stale"]
