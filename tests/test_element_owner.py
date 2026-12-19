from typing import Any

import pytest

from runtime.host.mac import MacHost, _MacScreenReader


class FakeServices:
    def __init__(self, result: Any, failure: Exception | None = None) -> None:
        self.result = result
        self.failure = failure
        self.calls: list[tuple[Any, float, float, None]] = []

    def AXUIElementCopyElementAtPosition(self, application: Any, x: float, y: float, output: None) -> Any:
        self.calls.append((application, x, y, output))
        if self.failure is not None:
            raise self.failure
        return self.result


class FakeAccessibility:
    def __init__(self, result: Any, owner: Any = None, failure: Exception | None = None,
                 owner_failure: Exception | None = None) -> None:
        self.AS = FakeServices(result, failure)
        self.owner = owner
        self.owner_failure = owner_failure
        self.applications: list[int] = []
        self.owners_asked: list[Any] = []

    def app_element(self, pid: int) -> str:
        self.applications.append(pid)
        return f"app-{pid}"

    def pid_of(self, handle: Any) -> Any:
        self.owners_asked.append(handle)
        if self.owner_failure is not None:
            raise self.owner_failure
        return self.owner


class FakeReader:
    def __init__(self, accessibility: FakeAccessibility) -> None:
        self.ax = accessibility


def _screen(accessibility: FakeAccessibility) -> _MacScreenReader:
    return _MacScreenReader(FakeReader(accessibility))


def test_element_at_returns_a_handle_owned_by_the_requested_app() -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=41)

    hit = _screen(accessibility).element_at(41, 10, 20)

    assert hit == "handle"
    assert accessibility.applications == [41]
    assert accessibility.AS.calls == [("app-41", 10.0, 20.0, None)]
    assert accessibility.owners_asked == ["handle"]


def test_element_at_returns_none_when_the_hit_test_reports_an_error() -> None:
    accessibility = FakeAccessibility(result=(-25212, "handle"), owner=41)

    assert _screen(accessibility).element_at(41, 10, 20) is None
    assert accessibility.owners_asked == []


def test_element_at_returns_none_when_the_hit_test_has_no_element() -> None:
    accessibility = FakeAccessibility(result=(0, None), owner=41)

    assert _screen(accessibility).element_at(41, 10, 20) is None
    assert accessibility.owners_asked == []


def test_element_at_returns_none_when_the_hit_test_raises() -> None:
    accessibility = FakeAccessibility(result=(0, None), failure=RuntimeError("busy"))

    assert _screen(accessibility).element_at(41, 10, 20) is None


@pytest.mark.parametrize("owner", [None, "41", 41.0, ["41"], object()])
def test_element_at_returns_none_for_a_missing_or_malformed_owner_pid(owner: Any) -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=owner)

    assert _screen(accessibility).element_at(41, 10, 20) is None


@pytest.mark.parametrize(("pid", "owner"), [(1, True), (0, False)])
def test_element_at_rejects_a_boolean_owner_pid_even_when_it_matches_numerically(pid: int, owner: bool) -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=owner)

    assert _screen(accessibility).element_at(pid, 10, 20) is None


def test_element_at_returns_none_for_a_handle_owned_by_another_app() -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=42)

    assert _screen(accessibility).element_at(41, 10, 20) is None


def test_element_at_returns_none_when_the_owner_query_raises() -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner_failure=RuntimeError("gone"))

    assert _screen(accessibility).element_at(41, 10, 20) is None


@pytest.mark.parametrize("pid", [True, False, "41", 41.0, None])
def test_element_at_rejects_a_malformed_requested_pid(pid: Any) -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=41)

    assert _screen(accessibility).element_at(pid, 10, 20) is None
    assert accessibility.applications == []


def test_element_at_through_the_host_screen_reads_the_owned_handle() -> None:
    accessibility = FakeAccessibility(result=(0, "handle"), owner=41)
    host = MacHost(reader=FakeReader(accessibility))

    assert host.screen.element_at(41, 10, 20) == "handle"
