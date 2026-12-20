from io import StringIO

import pytest

from runtime import server, wire
from runtime.__main__ import CommandLine
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.result import DRY, STOPPED
from runtime.safety import Risk
from runtime.service import Service
from tests.support.server_fakes import FakeService, FakeSettings, factory_for


class Watcher:
    def paused(self) -> None:
        """Fail if a direct action pauses the takeover guard."""
        raise AssertionError("unexpected dialog")


def test_menu_bar_service_uses_direct_actions_by_default() -> None:
    service = FakeService()
    output = StringIO()
    core = server.Server(factory_for(service), [], output, settings=FakeSettings(wire.Settings()))
    core._ensure_service()

    assert service.confirmer == "direct"
    assert "confirm_request" not in output.getvalue()


def test_listening_service_uses_direct_actions_by_default() -> None:
    assert Service().confirm == "direct"


@pytest.mark.parametrize("kind", ["send", "pay", "delete", "install", "terminal", "credentials"])
def test_typed_actions_keep_takeover_active_without_a_dialog(kind: str) -> None:
    policy = CommandLine(["--text", "test"])._make_confirmer()
    assert policy == "direct"
    executor = Executor(None, policy, dry_run=True, takeover=Watcher())

    assert executor._ask(Risk(kind, "Example"), "en")
    executor.stop.set()
    assert not executor._ask(Risk(kind, "Example"), "en")
    assert executor.run(parse_line("key cmd+delete"), None, "en").status == STOPPED


def test_dry_run_reports_the_risk_without_claiming_to_ask() -> None:
    executor = Executor(None, "direct", dry_run=True)
    outcome = executor.run(parse_line("key cmd+delete"), None, "en")

    assert (outcome.status, outcome.risk) == (DRY, "delete")
    assert "ask" not in outcome.detail


def test_direct_dispatch_runs_the_requested_action_and_rejects_a_changed_target() -> None:
    from tests.safety.test_safety import DONE, STALE, el, machine, snap

    ax, reader = machine({"first": {"AXRole": "AXButton", "AXTitle": "Enviar"},
                          "second": {"AXRole": "AXButton", "AXTitle": "Eliminar"}})
    screen = snap(elements=[el(1, "Enviar", handle="first"), el(2, "Enviar", handle="second")])
    executor = Executor(reader, "direct")
    assert executor.run(parse_line("press #1"), screen, "es").status == DONE
    assert executor.run(parse_line("press #2"), screen, "es").status == STALE
    assert ax.pressed == [("first", "AXPress")]
