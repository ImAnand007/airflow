from __future__ import annotations

from runtime.history import clear_decisions, decisions_path
from runtime.session import MAX_LOG_BYTES, append_jsonl


def test_malformed_max_bytes_falls_back_to_the_default_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "not-a-number")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "1")
    path = tmp_path / "decisions.jsonl"
    oversized = {"i": 0, "pad": "x" * (MAX_LOG_BYTES + 1)}

    append_jsonl(str(path), oversized)
    append_jsonl(str(path), {"i": 1})

    assert (tmp_path / "decisions.jsonl.1").exists()
    assert path.exists()


def test_malformed_backups_falls_back_and_keeps_rotation(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "many")
    path = tmp_path / "decisions.jsonl"

    for index in range(20):
        append_jsonl(str(path), {"i": index, "pad": "x" * 40})

    assert (tmp_path / "decisions.jsonl.1").exists()
    assert (tmp_path / "decisions.jsonl.3").exists()
    assert not (tmp_path / "decisions.jsonl.4").exists()


def test_huge_backups_is_bounded_to_the_safe_default(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "9" * 5000)
    path = tmp_path / "decisions.jsonl"

    for index in range(8):
        append_jsonl(str(path), {"i": index, "pad": "x" * 40})

    assert (tmp_path / "decisions.jsonl.1").exists()
    assert (tmp_path / "decisions.jsonl.3").exists()
    assert not (tmp_path / "decisions.jsonl.4").exists()


def test_negative_backups_falls_back_without_disabling_rotation(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "-5")
    path = tmp_path / "decisions.jsonl"

    for index in range(12):
        append_jsonl(str(path), {"i": index, "pad": "x" * 40})

    assert (tmp_path / "decisions.jsonl.1").exists()
    assert (tmp_path / "decisions.jsonl.3").exists()
    assert not (tmp_path / "decisions.jsonl.4").exists()


def test_zero_backups_removes_older_rotations(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "120")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "0")
    path = tmp_path / "decisions.jsonl"
    rotation = tmp_path / "decisions.jsonl.1"
    path.write_text("old\n", encoding="utf-8")
    rotation.write_text("older\n", encoding="utf-8")

    for index in range(6):
        append_jsonl(str(path), {"i": index, "pad": "x" * 40})

    assert path.exists()
    assert not rotation.exists()


def test_append_preserves_an_unrelated_unicode_suffix_file(monkeypatch, tmp_path):
    monkeypatch.setenv("FREEFALL_LOG_MAX_BYTES", "1000")
    monkeypatch.setenv("FREEFALL_LOG_BACKUPS", "2")
    path = tmp_path / "decisions.jsonl"
    unrelated = tmp_path / "decisions.jsonl.\u00b2"
    unrelated.write_text("keep\n", encoding="utf-8")

    append_jsonl(str(path), {"i": 0})

    assert path.exists()
    assert unrelated.read_text(encoding="utf-8") == "keep\n"


def test_clear_decisions_removes_only_the_decision_log_and_its_rotations(tmp_path):
    base = decisions_path(str(tmp_path))
    with open(base, "w", encoding="utf-8") as file:
        file.write('{"route": "local"}\n')
    with open(base + ".1", "w", encoding="utf-8") as file:
        file.write('{"route": "cloud"}\n\n')
    unrelated = [
        tmp_path / "decisions.jsonl.backup",
        tmp_path / "decisions.jsonl.1.tmp",
        tmp_path / "decisions.jsonl.\u00b2",
        tmp_path / "decisions.jsonl.\u0661",
        tmp_path / "other.jsonl",
    ]
    for path in unrelated:
        path.write_text("other\n", encoding="utf-8")

    entries = clear_decisions(str(tmp_path))

    assert entries == 2
    assert not (tmp_path / "decisions.jsonl").exists()
    assert not (tmp_path / "decisions.jsonl.1").exists()
    assert all(path.exists() for path in unrelated)


def test_clear_decisions_with_an_empty_folder_clears_the_current_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "decisions.jsonl").write_text('{"route": "local"}\n', encoding="utf-8")
    (tmp_path / "decisions.jsonl.1").write_text('{"route": "cloud"}\n', encoding="utf-8")

    entries = clear_decisions("")

    assert entries == 2
    assert not (tmp_path / "decisions.jsonl").exists()
    assert not (tmp_path / "decisions.jsonl.1").exists()


def test_clear_decisions_missing_folder_does_not_create_it(tmp_path):
    missing = tmp_path / "missing"

    entries = clear_decisions(str(missing))

    assert entries == 0
    assert not missing.exists()
