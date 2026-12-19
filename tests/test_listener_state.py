from __future__ import annotations

from queue import Queue

from runtime.service import Service


class DeniedListener(Service):
    def _listen(self, source: object, once: bool) -> None:
        raise PermissionError("permission denied")


def test_failed_listener_is_stopped_instead_of_advertising_an_active_microphone() -> None:
    events: Queue[tuple[str, str]] = Queue()

    def capture(kind: str, payload: dict[str, str]) -> None:
        events.put((kind, payload.get("value", "")))

    service = DeniedListener(overlay=False, on_event=capture)
    try:
        service.start()
        assert events.get(timeout=2)[0] == "error"
        assert events.get(timeout=2) == ("state", "stopped")
    finally:
        service.close()
