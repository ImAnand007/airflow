import pytest

from runtime import localdraft, plancontext

from tests.planning.test_plancontext import APP, WINDOW, Accessibility, Reader, Watch, binding, snapshot


class PermissiveWatch:
    def __init__(self, pid: object = 1, alive: object = True) -> None:
        self.pid, self.alive = pid, alive

    def has_reported(self, mark: int) -> bool:
        return True

    def changed_since(self, mark: int) -> bool:
        return False


class RaisingWatch:
    def __init__(self, failure: str) -> None:
        self.failure = failure

    @property
    def pid(self) -> int:
        if self.failure == "pid":
            raise RuntimeError("watch failed")
        return 1

    @property
    def alive(self) -> bool:
        if self.failure == "alive":
            raise RuntimeError("watch failed")
        return True

    def has_reported(self, mark: int) -> bool:
        if self.failure == "has_reported":
            raise RuntimeError("watch failed")
        return True

    def changed_since(self, mark: int) -> bool:
        if self.failure == "changed_since":
            raise RuntimeError("watch failed")
        return False


class RaisingFrontReader(Reader):
    def front(self) -> dict | None:
        raise RuntimeError("front failed")


class MalformedFrontReader:
    ax = Accessibility()

    def __init__(self, front: object) -> None:
        self.front_value = front

    def front(self) -> object:
        return self.front_value


class RaisingAccessibilityReader:
    @property
    def ax(self) -> object:
        raise RuntimeError("accessibility failed")

    def front(self) -> dict:
        return dict(APP)


class ExplodingBinding:
    window = WINDOW

    def matches(self, accessibility: object, pid: int) -> bool:
        raise RuntimeError("binding failed")


def make_pre_read(watch: object, mark: object = 1, pid: object = 1) -> localdraft.PreRead:
    return localdraft.PreRead(watch, mark, 2, pid, WINDOW, 7)


def test_snapshot_check_fails_closed_when_reader_front_raises() -> None:
    assert not plancontext.snapshot_is_current(snapshot(binding()), RaisingFrontReader())


def test_snapshot_check_fails_closed_when_reader_accessibility_raises() -> None:
    assert not plancontext.snapshot_is_current(snapshot(binding()), RaisingAccessibilityReader())


@pytest.mark.parametrize("front", ["bad", True, {"pid": True}])
def test_snapshot_check_fails_closed_on_malformed_front(front: object) -> None:
    assert not plancontext.snapshot_is_current(snapshot(binding()), MalformedFrontReader(front))


def test_snapshot_check_fails_closed_when_binding_match_raises() -> None:
    assert not plancontext.snapshot_is_current(snapshot(ExplodingBinding()), Reader())


@pytest.mark.parametrize("pid", [True, False, 0, -1, 1.0, "1", None])
def test_pre_read_rejects_malformed_pid(pid: object) -> None:
    read = make_pre_read(Watch(pid=1), pid=pid)
    assert not plancontext.read_is_current(snapshot(binding()), read, Reader(), 2)


@pytest.mark.parametrize("mark", [True, False, 0, -1, 1.0, "1", None])
def test_pre_read_rejects_malformed_mark(mark: object) -> None:
    read = make_pre_read(PermissiveWatch(), mark=mark)
    assert not plancontext.read_is_current(snapshot(binding()), read, Reader(), 2)


@pytest.mark.parametrize("pid", [True, False, 0, -1, 1.0, "1", None])
def test_pre_read_rejects_malformed_watch_pid(pid: object) -> None:
    read = make_pre_read(PermissiveWatch(pid=pid))
    assert not plancontext.read_is_current(snapshot(binding()), read, Reader(), 2)


@pytest.mark.parametrize("failure", ["pid", "alive", "has_reported", "changed_since"])
def test_pre_read_fails_closed_when_watch_query_raises(failure: str) -> None:
    read = make_pre_read(RaisingWatch(failure))
    assert not plancontext.read_is_current(snapshot(binding()), read, Reader(), 2)


@pytest.mark.parametrize("mark", [True, False, 0, -1, 1.0, "1", None])
def test_seen_rejects_malformed_mark(mark: object) -> None:
    seen = (snapshot(binding()), (PermissiveWatch(), mark))
    assert not plancontext.seen_is_current(seen, Reader())


@pytest.mark.parametrize("pid", [True, False, 0, -1, 1.0, "1", None])
def test_seen_rejects_malformed_watch_pid(pid: object) -> None:
    seen = (snapshot(binding()), (PermissiveWatch(pid=pid), 4))
    assert not plancontext.seen_is_current(seen, Reader())


@pytest.mark.parametrize("failure", ["pid", "alive", "has_reported", "changed_since"])
def test_seen_fails_closed_when_watch_query_raises(failure: str) -> None:
    seen = (snapshot(binding()), (RaisingWatch(failure), 4))
    assert not plancontext.seen_is_current(seen, Reader())
