import sqlite3
from pathlib import Path

import pytest

from runtime.intelligence.outcomes import ALLOWED_MODELS, Outcome, preferred, record
from runtime.metrics import Event, Store

FIRST = "deepseek/deepseek-v4.1-flash-1214"
SECOND = "openai/gpt-6.1-terra"


def prepare(path: Path) -> None:
    """Create an enabled metrics database at path."""
    assert Store(path).record(Event("command", "rules"))


def record_many(
    path: Path,
    model: str = FIRST,
    count: int = 5,
    success: bool = True,
    duration_ms: int = 100,
    cost_usd: float | None = 0.01,
    category: str = "complex",
) -> None:
    for _ in range(count):
        record(path, Outcome(category, model, success, duration_ms, cost_usd))


def test_missing_database_returns_first_candidate_and_creates_no_file(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "usage.sqlite3"

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST
    record(path, Outcome("complex", SECOND, True, 10, 0.01))

    assert not path.exists()
    assert not path.parent.exists()


def test_record_persists_the_dedicated_table_and_bounds_history(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    for index in range(120):
        record(path, Outcome("complex", FIRST, True, index, 0.01))

    with sqlite3.connect(path) as connection:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(route_outcomes)")]
        rows = connection.execute(
            "SELECT category, model, success, duration_ms, cost_usd FROM route_outcomes"
        ).fetchall()

    assert columns == ["at", "category", "model", "success", "duration_ms", "cost_usd"]
    assert len(rows) == 100
    assert sorted(row[3] for row in rows) == list(range(20, 120))
    assert all(row[:3] == ("complex", FIRST, 1) and row[4] == 0.01 for row in rows)


def test_disabled_metrics_ignore_and_skip_route_outcomes(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, success=False)
    record_many(path, SECOND, success=True)
    store = Store(path)
    assert store.set_enabled(False)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST
    record(path, Outcome("complex", SECOND, True, 10, 0.01))

    with sqlite3.connect(path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM route_outcomes").fetchone()[0]

    assert count == 10


@pytest.mark.parametrize(
    "outcome",
    [
        Outcome("complex", FIRST, True, 10, 0.01),
        Outcome("visual", SECOND, False, 0, None),
        Outcome("complex", FIRST, True, 2**63 - 1, 2**63 - 1),
        *(Outcome("recovery", model, True, 1, 0.0) for model in ALLOWED_MODELS),
    ],
)
def test_whitelisted_models_are_accepted(outcome: Outcome) -> None:
    assert outcome.model in ALLOWED_MODELS
    assert outcome.category in {"complex", "visual", "recovery"}


@pytest.mark.parametrize(
    ("category", "model", "success", "duration_ms", "cost_usd"),
    [
        ("other", FIRST, True, 10, 0.01),
        ("complex", "unlisted/model", True, 10, 0.01),
        ("complex", FIRST, 1, 10, 0.01),
        ("complex", FIRST, True, -1, 0.01),
        ("complex", FIRST, True, 10.5, 0.01),
        ("complex", FIRST, True, True, 0.01),
        ("complex", FIRST, True, 10, -0.01),
        ("complex", FIRST, True, 10, float("nan")),
        ("complex", FIRST, True, 10, float("inf")),
        ("complex", FIRST, True, 10, True),
        ("complex", FIRST, True, 2**63, 0.01),
        ("complex", FIRST, True, 10, 2**63),
        ("complex", FIRST, True, 10, 10**400),
    ],
)
def test_invalid_outcomes_are_rejected(
    category: str,
    model: str,
    success: bool,
    duration_ms: int,
    cost_usd: float | None,
) -> None:
    with pytest.raises(ValueError):
        Outcome(category, model, success, duration_ms, cost_usd)


def test_preferred_rejects_unknown_categories_and_empty_candidates(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"

    with pytest.raises(ValueError):
        preferred(path, "other", (FIRST,))
    with pytest.raises(ValueError):
        preferred(path, "complex", ())


def test_preferred_rejects_an_unlisted_baseline_before_reading_history(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "usage.sqlite3"

    with pytest.raises(ValueError):
        preferred(path, "complex", ("unlisted/model", FIRST))

    assert not path.exists()


def test_baseline_needs_five_samples_before_a_better_challenger_can_win(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, count=4, success=False, cost_usd=0.05, duration_ms=500)
    record_many(path, SECOND, count=6, success=True, cost_usd=0.01, duration_ms=100)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_challenger_needs_five_samples_before_it_can_win(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, count=6, success=False, cost_usd=0.05, duration_ms=500)
    record_many(path, SECOND, count=4, success=True, cost_usd=0.01, duration_ms=100)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_higher_task_success_wins_before_cost_and_latency(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, count=5, success=True, cost_usd=0.01, duration_ms=100)
    record_many(path, FIRST, count=5, success=False, cost_usd=0.01, duration_ms=100)
    record_many(path, SECOND, count=10, success=True, cost_usd=0.05, duration_ms=500)

    assert preferred(path, "complex", (FIRST, SECOND)) == SECOND


def test_lower_cost_wins_when_success_is_comparable(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, cost_usd=0.02, duration_ms=100)
    record_many(path, SECOND, cost_usd=0.01, duration_ms=150)

    assert preferred(path, "complex", (FIRST, SECOND)) == SECOND


def test_a_costlier_challenger_cannot_win_on_latency_alone(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, cost_usd=0.01, duration_ms=500)
    record_many(path, SECOND, cost_usd=0.02, duration_ms=50)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_lower_latency_breaks_a_cost_tie(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, cost_usd=0.01, duration_ms=200)
    record_many(path, SECOND, cost_usd=0.01, duration_ms=100)

    assert preferred(path, "complex", (FIRST, SECOND)) == SECOND


def test_missing_costs_fall_back_to_latency(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, cost_usd=None, duration_ms=200)
    record_many(path, SECOND, cost_usd=None, duration_ms=100)

    assert preferred(path, "complex", (FIRST, SECOND)) == SECOND


def test_partially_missing_costs_are_not_compared(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, count=5, duration_ms=100, cost_usd=0.02)
    record_many(path, SECOND, count=4, duration_ms=100, cost_usd=0.001)
    record(path, Outcome("complex", SECOND, True, 100, None))

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


@pytest.mark.parametrize(
    ("baseline", "challenger", "tampering"),
    [
        ((True, 100, 0.01), (True, 100, 0.01), "UPDATE route_outcomes SET success = 2 WHERE model = ?"),
        ((False, 500, 0.05), (True, 100, 0.01), "UPDATE route_outcomes SET success = 'yes' WHERE model = ?"),
        ((True, 500, 0.01), (True, 100, 0.01), "UPDATE route_outcomes SET duration_ms = 'fast' WHERE model = ?"),
        ((True, 100, 0.05), (True, 100, 0.05), "UPDATE route_outcomes SET cost_usd = 'cheap' WHERE model = ?"),
    ],
)
def test_malformed_history_rows_are_rejected(
    tmp_path: Path,
    baseline: tuple[bool, int, float | None],
    challenger: tuple[bool, int, float | None],
    tampering: str,
) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, 5, *baseline)
    record_many(path, SECOND, 5, *challenger)
    with sqlite3.connect(path) as connection:
        connection.execute(tampering, (SECOND,))

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_small_differences_do_not_trigger_a_switch(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, cost_usd=0.01, duration_ms=100)
    record_many(path, SECOND, cost_usd=0.0099, duration_ms=99)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_small_success_differences_stay_with_a_reliable_baseline(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, count=19, success=True)
    record_many(path, FIRST, count=1, success=False)
    record_many(path, SECOND, count=20, success=True)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_histories_for_other_categories_are_not_used(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, category="complex", count=4, success=True)
    record_many(path, FIRST, category="complex", count=1, success=False)
    record_many(path, SECOND, category="complex", count=4, success=True)
    record_many(path, SECOND, category="complex", count=1, success=False)
    record_many(path, SECOND, category="visual", count=5, success=True)

    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST


def test_unlisted_models_in_the_table_and_outside_candidates_are_never_chosen(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    prepare(path)
    record_many(path, FIRST, success=False, cost_usd=0.05)
    record_many(path, "anthropic/claude-sonnet-5", success=True, cost_usd=0.01)
    with sqlite3.connect(path) as connection:
        for _ in range(10):
            connection.execute(
                "INSERT INTO route_outcomes (at, category, model, success, duration_ms, cost_usd) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (1.0, "complex", "unlisted/model", 1, 1, 0.001),
            )
        connection.commit()

    result = preferred(path, "complex", (FIRST, "unlisted/model"))

    assert result == FIRST
    assert result in (FIRST, "unlisted/model")


def test_unavailable_or_unsafe_storage_is_ignored(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a database")
    record(corrupt, Outcome("complex", FIRST, True, 10, 0.01))
    assert preferred(corrupt, "complex", (FIRST, SECOND)) == FIRST

    target = tmp_path / "target"
    target.write_bytes(b"unrelated")
    path = tmp_path / "usage.sqlite3"
    path.symlink_to(target)
    record(path, Outcome("complex", FIRST, True, 10, 0.01))
    assert preferred(path, "complex", (FIRST, SECOND)) == FIRST
    assert target.read_bytes() == b"unrelated"
