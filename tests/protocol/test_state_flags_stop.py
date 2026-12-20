"""The state flags while the service is stopping."""
from __future__ import annotations

from runtime import wire
from tests.protocol.test_state_flags import make_server, states
from tests.support.server_fakes import FakeService


class LateGuidingService(FakeService):
    def stop(self) -> None:
        """Report guiding once the service is ending, as a typed command can do."""
        super().stop()
        self.emit("guiding", {"value": True})


def test_a_guiding_report_during_a_stop_never_reaches_the_stopped_state() -> None:
    server, records = make_server(LateGuidingService())
    server._start()
    server._on_event("checking", {"value": True})
    server._on_event("guiding", {"value": True})

    server._stop()

    assert states(records)[-1] == wire.State("stopped")
