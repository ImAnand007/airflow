"""The planner is told the place the request started, so "here" and "this" have a referent."""
from runtime.axtree import Snapshot
from runtime.planner import user_message
from runtime.request import ORIGIN_PRIVATE, origin_line


def test_the_message_names_the_app_and_window_the_request_started_in() -> None:
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes"}, window="Shopping list")

    message = user_message("en", "paste it here", None, [], origin=snapshot)

    assert '<origin_data>\napp "Notes" window "Shopping list"\n</origin_data>' in message
    assert '"here" and "this"' in message


def test_a_private_place_is_told_only_as_private() -> None:
    snapshot = Snapshot(app={"name": "Mail", "bundle_id": "com.apple.mail"}, window="Inbox")

    message = user_message("en", "paste it here", None, [], origin=snapshot)

    assert "Mail" not in message and "Inbox" not in message
    assert ORIGIN_PRIVATE in message


def test_without_an_origin_the_message_is_unchanged() -> None:
    plain = user_message("es", "hola", None, [])

    with_origin = user_message("es", "hola", None, [], origin=None)

    assert with_origin == plain and "origin_data" not in plain


def test_origin_line_is_empty_without_a_snapshot() -> None:
    assert origin_line(None) == ""
