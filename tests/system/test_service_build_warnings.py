from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from runtime import wire
from runtime.server import Server
from runtime.service import Service
from tests.planning.test_live_connection import FakeLive
from tests.support.machine import capacity_policy
from tests.support.server_fakes import FakeSettings
from tests.system.test_service_startup import LoadingService

PLANNER_WARNING = "Cloud planner unavailable. Check Intelligence settings."
PLANNER_WARNING_IN_SPANISH = "El planificador en la nube no está disponible. Revisá los ajustes de Inteligencia."


def attach_client(service: Service) -> io.StringIO:
    records = io.StringIO()
    server = Server(lambda **kwargs: service, [], records, settings=FakeSettings(wire.Settings()))
    server._service = service
    service.on_event = server._on_event
    return records


def warnings_in(records: io.StringIO) -> list[str]:
    decoded = [json.loads(line) for line in records.getvalue().splitlines()]
    return [record["message"] for record in decoded if record["type"] == "warning"]


def test_a_warning_found_while_the_models_load_reaches_the_client() -> None:
    service = LoadingService(delay_in_seconds=0)
    service.is_selector_trained = False
    service.brain_name = "local"
    records = attach_client(service)

    with capacity_policy(8):
        service._load_models()

    assert len(warnings_in(records)) == 1
    assert "trained selector is not installed" in warnings_in(records)[0]


def test_an_unavailable_planner_is_told_once_for_each_choice_of_account(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", "retired-vendor")
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    service = Service(overlay=False)
    service.live = FakeLive()
    records = attach_client(service)

    connection = service._connect_planner(True)
    connection.refresh()
    connection.refresh()

    assert warnings_in(records) == [PLANNER_WARNING]

    connection.invalidate()
    connection.refresh()

    assert warnings_in(records) == [PLANNER_WARNING, PLANNER_WARNING]


@pytest.mark.parametrize(("language", "warning"), [
    ("es", PLANNER_WARNING_IN_SPANISH), ("en", PLANNER_WARNING), ("auto", PLANNER_WARNING), ("fr", PLANNER_WARNING),
])
def test_an_unavailable_planner_is_told_in_the_persons_language(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str, warning: str) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("FREEFALL_CLOUD", "1")
    monkeypatch.setenv("FREEFALL_PLANNER", "retired-vendor")
    monkeypatch.setenv("FREEFALL_PLANS", str(tmp_path / "plans.json"))
    service = Service(lang=language, overlay=False)
    service.live = FakeLive()
    records = attach_client(service)

    service._connect_planner(True)

    assert warnings_in(records) == [warning]
