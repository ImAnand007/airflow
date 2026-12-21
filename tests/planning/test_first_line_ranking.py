import sqlite3
from dataclasses import dataclass
from pathlib import Path

from runtime.intelligence.policy import MODELS, Policy, recommended
from runtime.intelligence.ranking import preferred

_LITE = MODELS["gemini"][0]
_FLASH = MODELS["gemini"][1]
_SAMPLES = 6


@dataclass(frozen=True)
class _Sample:
    model: str
    first_ms: float | None
    first_line_ms: float | None = None
    cost_usd: float | None = 0.01
    provider: str = "gemini"
    outcome: str = "ok"


def _write_history(path: Path, samples: list[_Sample], *, legacy_schema: bool = False) -> None:
    columns = (
        "at REAL NOT NULL, kind TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, "
        "first_ms REAL, cost_usd REAL, images INTEGER NOT NULL, outcome TEXT NOT NULL"
    )
    if not legacy_schema:
        columns += ", first_line_ms REAL"
    with sqlite3.connect(path) as connection:
        connection.execute(f"CREATE TABLE events ({columns})")
        connection.execute("CREATE TABLE preferences (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
        connection.execute("INSERT INTO preferences (id, enabled) VALUES (1, 1)")
        for at, sample in enumerate(samples):
            _insert(connection, at, sample, legacy_schema)


def _insert(connection: sqlite3.Connection, at: int, sample: _Sample,
            legacy_schema: bool) -> None:
    if legacy_schema:
        connection.execute(
            "INSERT INTO events (at, kind, provider, model, first_ms, cost_usd, images, outcome) "
            "VALUES (?, 'model', ?, ?, ?, ?, 0, ?)",
            (at, sample.provider, sample.model, sample.first_ms, sample.cost_usd, sample.outcome),
        )
        return

    connection.execute(
        "INSERT INTO events (at, kind, provider, model, first_ms, first_line_ms, cost_usd, images, outcome) "
        "VALUES (?, 'model', ?, ?, ?, ?, ?, 0, ?)",
        (at, sample.provider, sample.model, sample.first_ms, sample.first_line_ms,
         sample.cost_usd, sample.outcome),
    )


def _pause(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE preferences SET enabled = 0 WHERE id = 1")


def _balanced(account: str = "gemini") -> Policy:
    return Policy(primary=account)


def test_preferred_uses_first_line_when_first_token_and_first_line_disagree(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=900) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=300, first_line_ms=400) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) == _FLASH


def test_preferred_keeps_primary_when_its_first_line_is_faster_despite_slower_token(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=500, first_line_ms=300) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=50, first_line_ms=800) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_falls_back_to_first_token_when_relevant_models_have_no_first_line_data(
    tmp_path: Path,
) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=200, first_line_ms=None) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=100, first_line_ms=None) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) == _FLASH


def test_preferred_reads_legacy_schema_without_adding_first_line_column(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=200, first_line_ms=100) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=100, first_line_ms=900) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples, legacy_schema=True)

    assert preferred(path, "gemini", _balanced()) == _FLASH

    with sqlite3.connect(path) as connection:
        columns = [column[1] for column in connection.execute("PRAGMA table_info(events)")]
    assert "first_line_ms" not in columns


def test_preferred_does_not_mix_first_line_and_first_token_across_models(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=900) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=10, first_line_ms=None) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_returns_none_when_primary_lacks_first_line_and_candidate_has_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=10, first_line_ms=None) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=300, first_line_ms=400) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_requires_complete_first_line_samples_per_model(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        _Sample(_LITE, first_ms=10, first_line_ms=300),
        _Sample(_LITE, first_ms=10, first_line_ms=300),
        _Sample(_LITE, first_ms=10, first_line_ms=None),
        *[_Sample(_FLASH, first_ms=300, first_line_ms=500) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_requires_at_least_five_complete_samples_per_model(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=500) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=50, first_line_ms=100) for _ in range(_SAMPLES - 2)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_rejects_faster_first_line_when_cost_is_higher(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=500, first_line_ms=500, cost_usd=0.01) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=50, first_line_ms=100, cost_usd=0.03) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_rejects_models_with_failed_samples(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=500) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=50, first_line_ms=100) for _ in range(_SAMPLES - 1)],
        _Sample(_FLASH, first_ms=50, first_line_ms=100, outcome="error"),
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_rejects_models_with_missing_cost(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=500) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=50, first_line_ms=100) for _ in range(_SAMPLES - 1)],
        _Sample(_FLASH, first_ms=50, first_line_ms=100, cost_usd=None),
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_keeps_primary_when_first_line_averages_tie(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=500, first_line_ms=300, cost_usd=0.02) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=10, first_line_ms=300, cost_usd=0.01) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_ignores_faster_models_outside_the_same_family(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    default = MODELS["key"][0]
    sibling = MODELS["key"][1]
    other_vendor = MODELS["key"][2]
    samples = [
        *[_Sample(default, 50, 500, provider="openrouter") for _ in range(_SAMPLES)],
        *[_Sample(sibling, 50, 400, provider="openrouter") for _ in range(_SAMPLES)],
        *[_Sample(other_vendor, 1, 10, cost_usd=0.001, provider="openrouter") for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "key", _balanced("key")) == sibling


def test_preferred_only_uses_the_last_hundred_text_requests(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_FLASH, first_ms=10, first_line_ms=100) for _ in range(_SAMPLES)],
        *[_Sample(_LITE, first_ms=50, first_line_ms=900) for _ in range(100)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", _balanced()) is None


def test_preferred_never_overrides_an_explicit_model_or_fast_profile(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=900) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=300, first_line_ms=400) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)

    assert preferred(path, "gemini", Policy(primary="gemini", model=_LITE)) == _LITE
    assert preferred(path, "gemini", Policy(primary="gemini", profile="fast")) == recommended("gemini", "fast")
    assert preferred(path, "gemini", Policy(primary="gemini", profile="precise")) == recommended("gemini", "precise")


def test_preferred_returns_none_when_collection_is_paused(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    samples = [
        *[_Sample(_LITE, first_ms=50, first_line_ms=900) for _ in range(_SAMPLES)],
        *[_Sample(_FLASH, first_ms=300, first_line_ms=400) for _ in range(_SAMPLES)],
    ]
    _write_history(path, samples)
    _pause(path)

    assert preferred(path, "gemini", _balanced()) is None
