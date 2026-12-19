"""Forgetting what was learnt from past requests: the decision log and its rotations."""
from __future__ import annotations

from runtime.history import clear_decisions, decisions_path


def test_the_decision_log_and_its_rotations_go_and_are_counted(tmp_path):
    base = decisions_path(str(tmp_path))
    with open(base, "w", encoding="utf-8") as file:
        file.write('{"route": "local"}\n\n{"route": "cloud"}\n')
    with open(base + ".1", "w", encoding="utf-8") as file:
        file.write('{"route": "remembered"}\n')

    entries = clear_decisions(str(tmp_path))

    assert entries == 3
    assert not (tmp_path / "decisions.jsonl").exists()
    assert not (tmp_path / "decisions.jsonl.1").exists()


def test_a_folder_without_a_decision_log_says_nothing_went(tmp_path):
    assert clear_decisions(str(tmp_path)) == 0
