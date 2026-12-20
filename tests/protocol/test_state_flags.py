"""The two optional state flags the client shows: a check in flight, and guiding."""
from __future__ import annotations

import io

from runtime import server as server_module
from runtime import wire
from tests.support.server_fakes import FakePermissions, FakeService, FakeSettings, factory_for
from tests.support.server_streams import Recording


def make_server(service: object | None = None) -> tuple[server_module.Server, Recording]:
    records = Recording()
    server = server_module.Server(
        factory_for(service if service is not None else FakeService()),
        [],
        records,
        error_writer=io.StringIO(),
        settings=FakeSettings(wire.Settings()),
        permissions=FakePermissions({}),
        presence=lambda: (False, None),
    )
    return server, records


def states(records: Recording) -> list[wire.State]:
    return [record for record in records.records() if isinstance(record, wire.State)]


def test_a_check_in_flight_rides_the_current_state_and_is_cleared_after() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "thinking"})

    server._on_event("checking", {"value": True})
    server._on_event("checking", {"value": False})

    assert states(records) == [wire.State("thinking"), wire.State("thinking", checking=True),
                               wire.State("thinking")]


def test_guiding_rides_every_state_until_it_is_cleared() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "thinking"})

    server._on_event("guiding", {"value": True})
    server._on_event("state", {"value": "acting"})
    server._on_event("guiding", {"value": False})

    assert states(records) == [wire.State("thinking"), wire.State("thinking", guiding=True),
                               wire.State("acting", guiding=True), wire.State("acting")]


def test_both_flags_can_ride_the_same_state() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "acting"})

    server._on_event("checking", {"value": True})
    server._on_event("guiding", {"value": True})

    assert states(records) == [wire.State("acting"), wire.State("acting", checking=True),
                               wire.State("acting", checking=True, guiding=True)]


def test_a_flag_that_did_not_change_is_not_told_again() -> None:
    server, records = make_server()

    server._on_event("checking", {"value": True})
    server._on_event("checking", {"value": True})
    server._on_event("guiding", {"value": False})

    assert states(records) == [wire.State("idle", checking=True)]


def test_an_idle_state_ends_guiding_by_itself() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "thinking"})
    server._on_event("guiding", {"value": True})

    server._on_event("state", {"value": "idle"})

    assert states(records)[-1] == wire.State("idle")


def test_a_stopped_state_never_carries_a_check_or_guiding() -> None:
    server, records = make_server()
    server._start()
    server._on_event("checking", {"value": True})
    server._on_event("guiding", {"value": True})

    server._stop()

    assert states(records)[-1] == wire.State("stopped")


def test_a_cancel_publishes_the_flags_it_drops() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "thinking"})
    server._on_event("checking", {"value": True})

    server._cancel()

    assert states(records)[-1] == wire.State("thinking")


def test_a_report_that_arrives_after_a_cancel_adds_no_record() -> None:
    server, records = make_server()
    server._on_event("state", {"value": "thinking"})
    server._on_event("checking", {"value": True})
    server._cancel()
    sent = len(states(records))

    server._on_event("checking", {"value": False})

    assert len(states(records)) == sent
