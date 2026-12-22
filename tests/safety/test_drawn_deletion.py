from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.consent import deletion_state_matches
from runtime.snapshot import Element, Snapshot

ROW = Element(2, "AXRow", "row", "Report", handle="row")


def window(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "Example", "bundle_id": "org.example.editor", "pid": 7}, window="Clip",
                    elements=list(elements))


@pytest.mark.parametrize(("rows", "is_strict", "runs"), [((), False, True), ((ROW,), False, False), ((), True, False)])
def test_a_window_that_only_draws_its_selection_takes_a_delete(rows: tuple[Element, ...], is_strict: bool, runs: bool,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))

    assert deletion_state_matches(window(*rows), window(*rows)) is runs
    assert not deletion_state_matches(window(*rows), replace(window(*rows), window="Other"))
