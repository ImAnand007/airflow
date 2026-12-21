from __future__ import annotations

import os

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.consent import Risk
from runtime.safety import classify, question

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}


def screen() -> Snapshot:
    return Snapshot(app=dict(APP), elements=[Element(1, "AXTextArea", "textarea", "nota", value="hola")])


def test_saving_a_new_file_in_the_home_folder_is_the_users_own_request():
    assert classify(parse_line('save "~/Documents/nota.txt"'), screen()) is None


def test_a_save_with_no_screen_to_read_is_still_the_users_own_request():
    assert classify(parse_line('save "~/Documents/nota.txt"'), None) is None


def test_saving_over_a_file_that_exists_is_classified_as_an_overwrite(tmp_path):
    path = tmp_path / "nota.txt"
    path.write_text("x")

    risk = classify(parse_line(f'save "{path}"'), screen())

    assert risk is not None and risk.kind == "overwrite"
    assert risk.what == os.path.realpath(str(path))


def test_saving_to_a_path_with_no_file_is_not_an_overwrite(tmp_path):
    missing = tmp_path / "nuevo.txt"

    assert classify(parse_line(f'save "{missing}"'), screen()) is None


def test_a_name_alone_is_looked_for_in_the_documents_and_not_where_the_process_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "Documents").mkdir()
    (tmp_path / "Documents" / "nota.txt").write_text("x")

    risk = classify(parse_line('save "nota.txt"'), screen())

    assert risk is not None and risk.what == os.path.realpath(tmp_path / "Documents" / "nota.txt")


def test_a_folder_with_the_name_of_the_document_is_not_overwritten_and_a_document_that_is_a_folder_is(tmp_path):
    for name in ("Trip", "Trip.rtfd"):
        (tmp_path / name).mkdir()

    risks = [classify(parse_line(f'save "{tmp_path / name}"'), screen()) for name in ("Trip", "Trip.rtfd")]

    assert [risk and risk.kind for risk in risks] == [None, "overwrite"]


def test_the_overwrite_question_names_the_file_in_both_languages():
    risk = Risk("overwrite", "~/Documents/nota.txt")

    assert "nota.txt" in question(risk, "en")
    assert "nota.txt" in question(risk, "es")
