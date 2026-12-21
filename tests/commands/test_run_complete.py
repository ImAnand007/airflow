"""A request is kept for "again" only when every line the rules issued came out done.

No Mac: the executor is a fake that returns a scripted status per line.
"""
from __future__ import annotations

from runtime.fast import READY
from tests.support.live_fakes import make

FIRST = 'open_app "Notes"'
SECOND = 'open_app "Maps"'
REQUEST = "primero abrí notas y después abrí mapas"
TABLE = {REQUEST: [(0, "open", READY, FIRST, "primero abrí notas"),
                   (1, "open", READY, SECOND, "abrí mapas")]}


def test_a_request_whose_last_line_did_not_end_done_is_not_remembered_as_clean() -> None:
    live, _, _ = make(TABLE, statuses={SECOND: "skipped"})
    try:
        live.finish(REQUEST, "en")
    finally:
        live.close()

    assert live.last_run is not None and not live.last_run.clean


def test_a_request_whose_lines_all_ended_done_is_remembered_as_clean() -> None:
    live, _, _ = make(TABLE)
    try:
        live.finish(REQUEST, "en")
    finally:
        live.close()

    assert live.last_run is not None and live.last_run.clean
