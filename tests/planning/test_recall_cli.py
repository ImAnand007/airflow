import pytest

from runtime.recall import store
from runtime.recall.__main__ import main
from runtime.recall.limits import MAX_VALUE_CHARACTERS
from runtime.recall.schema import Fact, global_scope

GLOBAL = global_scope()


@pytest.fixture
def recall_file(tmp_path, monkeypatch):
    path = tmp_path / "recall.json"
    monkeypatch.setenv("FREEFALL_RECALL", str(path))
    return path


def test_update_list_forget_and_clear_round_trip(recall_file, capsys):
    assert main(["update", "favorite drink", "flat white"]) == 0
    assert main(["update", "favorite cafe", "cortado"]) == 0

    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "global\tfavorite drink\tflat white",
        "global\tfavorite cafe\tcortado",
    ]

    assert main(["update", "Favorite Drink", "tea"]) == 0
    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "global\tfavorite cafe\tcortado",
        "global\tfavorite drink\ttea",
    ]

    assert main(["forget", "favorite drink"]) == 0
    assert main(["forget", "favorite drink"]) == 1
    assert main(["clear"]) == 0
    assert main(["list"]) == 0
    assert capsys.readouterr().out == ""


def test_update_with_app_scope_and_list_filters_by_app(recall_file, capsys):
    assert main(["update", "sign off", "Best, Sam", "--app", "com.apple.mail"]) == 0
    assert main(["update", "favorite drink", "flat white"]) == 0

    assert main(["list", "--app", "com.apple.mail"]) == 0
    assert capsys.readouterr().out.splitlines() == ["com.apple.mail\tsign off\tBest, Sam"]

    assert main(["list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "com.apple.mail\tsign off\tBest, Sam",
        "global\tfavorite drink\tflat white",
    ]

    assert main(["forget", "sign off", "--app", "com.apple.mail"]) == 0
    assert store.load(str(recall_file)) == [Fact(GLOBAL, "favorite drink", "flat white")]


def test_the_command_line_stores_cleaned_single_line_fields(recall_file):
    assert main(["update", "first\nsecond", "```\nhello\n```"]) == 0

    assert store.load(str(recall_file)) == [Fact(GLOBAL, "first second", "hello")]


def test_the_command_line_writes_only_its_own_file(recall_file):
    assert main(["update", "favorite drink", "flat white"]) == 0 and main(["clear"]) == 0

    assert [entry.name for entry in recall_file.parent.iterdir()] == ["recall.json"]


def test_invalid_updates_report_an_error_and_write_nothing(recall_file, capsys):
    assert main(["update", "note", "my password is hunter2"]) == 2
    assert "error" in capsys.readouterr().err

    assert main(["update", "note", "x" * (MAX_VALUE_CHARACTERS + 1)]) == 2
    assert "error" in capsys.readouterr().err

    assert main(["update", "note", "hello", "--app", "Mail"]) == 2
    assert "bundle id" in capsys.readouterr().err

    assert not recall_file.exists()


def test_the_command_line_refuses_a_corrupt_file_without_overwriting_it(recall_file, capsys):
    recall_file.write_text("{ not json", encoding="utf-8")

    assert main(["list"]) == 2
    assert main(["update", "note", "hello"]) == 2
    assert main(["clear"]) == 2
    assert "error" in capsys.readouterr().err
    assert recall_file.read_text(encoding="utf-8") == "{ not json"


def test_forgetting_an_invalid_key_reports_an_error(recall_file, capsys):
    assert main(["forget", "   "]) == 2
    assert "error" in capsys.readouterr().err
