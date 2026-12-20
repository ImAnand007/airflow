import pytest

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import capture_context, take_context

APP = {"pid": 4, "bundle_id": "org.example.board"}
CUT_SHORT = {"window": {"unread": 404, "truncated": "nodes", "nodes": 600}}


def _snapshot(stats: dict) -> Snapshot:
    return Snapshot(app=APP, window="Board", binding=Binding("board"), stats=stats)


def test_a_read_cut_short_is_still_pictured_when_the_gates_are_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})

    assert take_context(_snapshot(CUT_SHORT)) is not None
    assert capture_context(_snapshot(CUT_SHORT)) is not None


def test_a_read_cut_short_is_not_pictured_in_strict_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})

    assert take_context(_snapshot(CUT_SHORT)) is None


@pytest.mark.parametrize("strict", [True, False])
def test_a_read_that_failed_is_never_pictured(monkeypatch: pytest.MonkeyPatch, strict: bool) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": strict})

    assert take_context(_snapshot({"window": {"error": "cannot complete"}})) is None
    assert take_context(_snapshot({"error": "no window"})) is None
