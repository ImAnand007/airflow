import pytest

from runtime.appnotes import store
from runtime.appnotes.__main__ import main
from runtime.appnotes.schema import AppNote


@pytest.fixture
def notes_file(tmp_path, monkeypatch):
    path = tmp_path / "app-notes.json"
    monkeypatch.setenv("FREEFALL_APP_NOTES", str(path))
    return path


def test_add_list_remove_and_clear_round_trip(notes_file, capsys):
    assert main(["add", "Mail", "sign with 'Best, Sam'"]) == 0
    assert main(["add", "Safari", "open links in a new tab"]) == 0

    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Mail\tsign with 'Best, Sam'",
        "Safari\topen links in a new tab",
    ]

    assert main(["remove", "Mail"]) == 0
    assert main(["remove", "Mail"]) == 1

    assert main(["clear"]) == 0
    assert main(["list"]) == 0
    assert capsys.readouterr().out == ""


def test_the_command_line_stores_a_plain_line(notes_file):
    main(["add", "Mail", "first\nsecond"])

    assert store.load(str(notes_file)) == [AppNote("", "Mail", "first second")]


def test_adding_past_the_limit_reports_an_error(notes_file, capsys):
    for index in range(5):
        assert main(["add", "Mail", f"note {index}"]) == 0

    assert main(["add", "Mail", "one too many"]) == 2
    assert "error" in capsys.readouterr().err


def test_the_command_line_reads_and_writes_only_its_file(notes_file):
    main(["add", "Mail", "hello"])

    assert store.load(str(notes_file)) == [AppNote("", "Mail", "hello")]
