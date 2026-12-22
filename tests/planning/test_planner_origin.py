"""The planner is told the place the request started, so "here" and "this" have a referent."""
from pathlib import Path

import pytest

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.planner import user_message
from runtime.request import origin_line
from tests.planning.test_live_planner import make_planner


def test_the_message_names_the_app_and_window_the_request_started_in() -> None:
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes"}, window="Shopping list")

    message = user_message("en", "paste it here", None, [], origin=snapshot)

    assert '<origin_data>\napp "Notes" window "Shopping list"\n</origin_data>' in message
    assert '"here" and "this"' in message


def test_without_an_origin_the_message_is_unchanged() -> None:
    plain = user_message("es", "hola", None, [])

    with_origin = user_message("es", "hola", None, [], origin=None)

    assert with_origin == plain and "origin_data" not in plain


def test_origin_line_is_empty_without_a_snapshot() -> None:
    assert origin_line(None) == ""


def test_a_planner_that_sees_only_controls_is_not_told_the_window_title() -> None:
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes"}, window="Shopping list")

    message = user_message("en", "paste it here", None, [], private=True, origin=snapshot)

    assert '<origin_data>\napp "Notes"\n</origin_data>' in message


def test_the_live_planner_is_told_the_window_the_request_started_in(tmp_path: Path) -> None:
    planner, connector, _ = make_planner(tmp_path)

    planner.origin = Snapshot(app={"name": "Notes"}, window="Shopping list")
    list(planner.plan("en", "paste it here", None, []))

    assert "Shopping list" in connector.socket.transcript


def _showing(address: object) -> Snapshot:
    class Tree:
        def attr_raw(self, handle: object, name: str) -> object:
            return address if (handle, name) == ("window", "AXDocument") else None

    binding = Binding.capture({"_ax": "window", "role": "AXWindow"}, Tree())

    return Snapshot(app={"name": "Viewer"}, window="photo.png", binding=binding)


def test_the_planner_is_told_the_file_that_is_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", "/Users/someone")
    snapshot = _showing("file:///Users/someone/My%20photos/photo.png")

    assert origin_line(snapshot) == 'app "Viewer" window "photo.png" file "~/My photos/photo.png"'
    assert "My photos" not in origin_line(snapshot, private=True)


@pytest.mark.parametrize("address", [None, "", "https://example.com/photo.png", 7])
def test_a_window_that_shows_no_file_names_none(address: object) -> None:
    assert " file " not in origin_line(_showing(address))
