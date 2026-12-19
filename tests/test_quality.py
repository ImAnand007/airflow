import pytest

from benchmark.quality import quality_from, quality_table


def test_duration_prefers_the_command_clock_and_keeps_missing_counts_unknown() -> None:
    first = quality_from({"ms_done": 50, "seconds": 1, "steps": 4, "no_effect_steps": 1})
    second = quality_from({"seconds": 0.15, "steps": 3, "confirmations": 1})

    rows = quality_table({"sample": [first, second]})

    assert first.completion_ms == 50 and second.completion_ms == 150
    assert rows[-1].endswith(" | 7 | - | - | - |")


@pytest.mark.parametrize("row", [
    {"ms_done": False}, {"seconds": -1}, {"ms_done": float("inf")}, {"steps": 1.5}, {"false_activations": True},
])
def test_malformed_safety_or_latency_measurements_do_not_enter_the_summary(row: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        quality_from(row)
