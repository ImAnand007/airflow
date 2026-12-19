import json
from pathlib import Path

import pytest

from tools.checks import sizes


def test_new_source_at_the_limit_passes() -> None:
    findings = sizes.check_counts({"tests/test_new.py": 300}, {})

    assert findings == []


def test_new_source_above_the_limit_fails() -> None:
    findings = sizes.check_counts({"tools/checks/new.py": 301}, {})

    assert [finding.source for finding in findings] == ["tools/checks/new.py"]
    assert "301" in findings[0].describe()


def test_baseline_source_may_not_grow() -> None:
    findings = sizes.check_counts({"runtime/live.py": 2420}, {"runtime/live.py": 2419})

    assert [finding.source for finding in findings] == ["runtime/live.py"]
    assert "grew" in findings[0].reason


def test_baseline_source_may_shrink_above_the_limit() -> None:
    findings = sizes.check_counts({"runtime/live.py": 2400}, {"runtime/live.py": 2419})

    assert findings == []


def test_baseline_entry_is_stale_when_source_fits_the_limit() -> None:
    findings = sizes.check_counts({"runtime/live.py": 300}, {"runtime/live.py": 400})

    assert [finding.source for finding in findings] == ["runtime/live.py"]
    assert "stale" in findings[0].reason


def test_baseline_entry_is_stale_when_source_is_not_tracked() -> None:
    findings = sizes.check_counts({}, {"runtime/removed.py": 400})

    assert [finding.source for finding in findings] == ["runtime/removed.py"]


def test_reduced_baseline_lowers_caps_and_drops_resolved_files() -> None:
    counts = {"runtime/live.py": 320, "tests/test_big.py": 250, "tests/test_new.py": 120}
    baseline = {"runtime/live.py": 350, "tests/test_big.py": 310}

    reduced, findings = sizes.reduce_baseline(counts, baseline)

    assert findings == []
    assert reduced == {"runtime/live.py": 320}


def test_reduced_baseline_refuses_to_add_a_new_oversized_file() -> None:
    reduced, findings = sizes.reduce_baseline({"runtime/new.py": 301}, {})

    assert reduced == {}
    assert [finding.source for finding in findings] == ["runtime/new.py"]


def test_reduced_baseline_refuses_to_raise_an_existing_cap() -> None:
    reduced, findings = sizes.reduce_baseline({"runtime/live.py": 360}, {"runtime/live.py": 350})

    assert reduced == {}
    assert [finding.source for finding in findings] == ["runtime/live.py"]


def test_print_reduced_baseline_emits_json(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = sizes.print_reduced_baseline({"runtime/live.py": 320}, {"runtime/live.py": 350})

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == {"runtime/live.py": 320}


def test_print_reduced_baseline_refuses_growth_without_json(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = sizes.print_reduced_baseline({"runtime/live.py": 360}, {"runtime/live.py": 350})
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "runtime/live.py" in captured.err


def test_tracked_sources_include_roots_and_exclude_vendor() -> None:
    output = (
        b"vendor/earlybird/engine.py\0"
        b"runtime/live.py\0"
        b"tests/system/test_size_control.py\0"
        b"tools/checks/sizes.py\0"
        b"benchmark/tasks.py\0"
        b"documentation/notes.md\0"
    )

    sources = sizes.parse_tracked_sources(output)

    assert sources == [
        "benchmark/tasks.py",
        "runtime/live.py",
        "tests/system/test_size_control.py",
        "tools/checks/sizes.py",
    ]


@pytest.mark.parametrize(
    "raw",
    [
        [],
        {"vendor/earlybird/engine.py": 400},
        {"../outside.py": 400},
        {"/absolute.py": 400},
        {"runtime/live.py": 300},
        {"runtime/live.py": True},
        {"runtime/live.py": "400"},
    ],
)
def test_malformed_baseline_is_rejected(raw: object) -> None:
    with pytest.raises(sizes.SizeControlError):
        sizes.parse_baseline(raw)


def test_count_lines_uses_physical_lines(tmp_path: Path) -> None:
    source = tmp_path / "module.py"
    source.write_text("first = 1\nsecond = 2\n", encoding="utf-8")

    assert sizes.count_lines(source) == 2


def test_missing_baseline_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(sizes.SizeControlError):
        sizes.load_baseline(tmp_path / "sizes.json")


def test_serialized_baseline_is_sorted_and_round_trips() -> None:
    text = sizes.serialize_baseline({"runtime/z.py": 400, "runtime/a.py": 320})

    assert text.index("runtime/a.py") < text.index("runtime/z.py")
    assert sizes.parse_baseline(json.loads(text)) == {
        "runtime/a.py": 320,
        "runtime/z.py": 400,
    }
