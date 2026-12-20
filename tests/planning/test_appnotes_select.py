import pytest

from runtime.appnotes import select
from runtime.appnotes.schema import AppNote
from runtime.snapshot import Snapshot


def front(bundle_id: str, name: str) -> Snapshot:
    return Snapshot(app={"bundle_id": bundle_id, "name": name})


def test_only_the_notes_of_the_app_in_front_are_returned():
    notes = [AppNote("com.apple.mail", "Mail", "sign with 'Best, Sam'"),
             AppNote("com.apple.Safari", "Safari", "open links in a new tab")]

    lines = select.for_app(notes, front("com.apple.mail", "Mail"))

    assert lines[0] == select.prompt()
    assert lines[1:] == ["sign with 'Best, Sam'"]


def test_the_folded_app_name_matches_when_no_bundle_id_is_known():
    notes = [AppNote("", "Mail", "sign with 'Best, Sam'")]

    lines = select.for_app(notes, front("", "MAIL"))

    assert lines[1:] == ["sign with 'Best, Sam'"]


def test_the_bundle_id_matches_an_app_whose_name_differed():
    notes = [AppNote("com.apple.mail", "Correo", "sign with 'Best, Sam'")]

    lines = select.for_app(notes, front("com.apple.mail", "Mail"))

    assert lines[1:] == ["sign with 'Best, Sam'"]


def test_an_app_without_notes_gives_no_lines():
    notes = [AppNote("com.apple.mail", "Mail", "hello")]

    assert select.for_app(notes, front("com.apple.Safari", "Safari")) == []


def test_no_notes_at_all_gives_no_lines():
    assert select.for_app([], front("com.apple.mail", "Mail")) == []


def test_the_returned_notes_are_cleaned():
    notes = [AppNote("com.apple.mail", "Mail", "```\n# Sign off\n> with care\n```")]

    lines = select.for_app(notes, front("com.apple.mail", "Mail"))

    assert lines[1] == "Sign off with care"


def test_a_note_that_cleans_to_nothing_is_not_sent():
    notes = [AppNote("com.apple.mail", "Mail", "```")]

    assert select.for_app(notes, front("com.apple.mail", "Mail")) == []


def test_the_prefix_says_pure_preferences_and_never_permission():
    text = select.prompt()

    assert "preferences" in text
    assert "never permission" in text
    for word in ("send", "delete", "pay"):
        assert word in text


def test_the_prefix_is_one_line():
    assert "\n" not in select.prompt()


@pytest.mark.parametrize("missing", [{}, {"bundle_id": None}, {"name": None}])
def test_a_read_without_app_identity_gives_no_lines(missing):
    assert select.for_app([AppNote("", "Mail", "hello")], Snapshot(app=missing)) == []
