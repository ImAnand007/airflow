from __future__ import annotations

from runtime import ready
from runtime.desktopstate import NotificationMetadata, ObservedNotification


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0
        self.now += seconds


def sample_snapshot(label: str = "A"):
    from runtime.axtree import Element, Snapshot

    element = Element(id=1, role="AXButton", kind="button", label=label)
    return Snapshot(app={"pid": 1, "bundle_id": "org.example.app"}, window="Notes", elements=[element])


def test_observer_reports_metadata_to_listeners_and_wakes_change_waits() -> None:
    seen: list[ObservedNotification] = []
    metadata = NotificationMetadata(role="AXButton", subrole="AXPress", window="Notes")
    observer = ready.Observer(9, describe=lambda element, notification: metadata, clock=lambda: 4.5)
    observer.on_notification(seen.append)

    observer._callback(None, None, "AXValueChanged", None)

    assert seen == [ObservedNotification(9, "AXValueChanged", 4.5, metadata)]
    assert observer.last_at == 4.5
    assert observer.heard == 1
    assert observer.wait_change(0, 0.0) is True
    assert observer.wait_change(1, 0.0) is False


def test_observer_metadata_failure_never_breaks_a_notification() -> None:
    seen: list[ObservedNotification] = []

    def broken(element: object, notification: str) -> NotificationMetadata:
        raise RuntimeError("metadata unavailable")

    observer = ready.Observer(4, describe=broken)
    observer.on_notification(seen.append)

    observer._callback(None, None, "AXLayoutComplete", None)

    assert len(seen) == 1
    assert seen[0].metadata == NotificationMetadata()
    assert seen[0].name == "AXLayoutComplete"


def test_a_deaf_observer_does_not_sleep_in_wait_change() -> None:
    observer = ready.Observer(3)

    assert observer.wait_change(0, 10.0) is False


def test_wait_change_returns_at_once_when_stopped() -> None:
    observer = ready.Observer(3)

    assert observer.wait_change(0, 10.0, stopped=lambda: True) is False


def test_wait_stable_checks_the_stop_guard_before_reading_or_sleeping() -> None:
    clock = Clock()
    reads: list[int] = []

    result = ready.wait_stable(
        lambda: reads.append(1) or sample_snapshot(),
        timeout_s=5.0,
        clock=clock,
        sleep=clock.sleep,
        stopped=lambda: True,
    )

    assert result["stable"] is False
    assert result["samples"] == 0
    assert reads == []
    assert clock.now == 0.0


def test_wait_stable_uses_a_native_event_wake_instead_of_blind_polling() -> None:
    clock = Clock()
    counter = [0]

    def sample():
        counter[0] += 1
        return sample_snapshot(f"L{counter[0]}")

    def wake(seconds: float) -> None:
        clock.now += min(seconds, 0.01)

    result = ready.wait_stable(
        sample,
        timeout_s=0.5,
        interval_s=0.12,
        clock=clock,
        sleep=clock.sleep,
        wake=wake,
    )

    assert result["stable"] is False
    assert result["samples"] > 4
    assert result["ms"] == 0.5 * 1000.0
