from __future__ import annotations

from benchmark import frames


def test_synthetic_windows_are_deterministic_and_scaled() -> None:
    one_x = frames.synthetic_window(1)
    two_x = frames.synthetic_window(2)

    assert one_x.size == (1512, 982)
    assert two_x.size == (3024, 1964)
    assert one_x.tobytes() == frames.synthetic_window(1).tobytes()
    assert two_x.tobytes() == frames.synthetic_window(2).tobytes()


def test_benchmark_reports_dimensions_size_and_parity_digest() -> None:
    summary = frames.run_benchmark(warm_up_runs=0, runs=1)

    assert [case.name for case in summary.cases] == ["window-1x", "surface-1x", "window-2x", "surface-2x"]
    for case in summary.cases:
        assert case.image_width == round(frames.WINDOW_FRAME[2]) * case.scale
        assert case.image_height == round(frames.WINDOW_FRAME[3]) * case.scale
        assert (case.picture_width, case.picture_height) == (
            round(case.element_frame[2]),
            round(case.element_frame[3]),
        )
        assert case.size_bytes > 0
        assert len(case.digest) == 64
        assert case.median_ms >= 0
        assert case.p95_ms == case.median_ms


def test_benchmark_digest_is_repeatable_for_the_same_case() -> None:
    case = frames.build_cases()[1]

    first = frames.measure_case(case, warm_up_runs=0, runs=1)
    second = frames.measure_case(case, warm_up_runs=0, runs=1)

    assert first.digest == second.digest
    assert first.size_bytes == second.size_bytes
    assert (first.picture_width, first.picture_height) == (second.picture_width, second.picture_height)
