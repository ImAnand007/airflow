from dataclasses import replace

from benchmark.challenges.desktop import router
from benchmark.challenges.quick import Result, check, measure, requests
from runtime.fast import Router


def _without_timing(result: Result) -> Result:
    return replace(result, ms_done=0.0)


def test_measure_matches_individual_checks_when_tasks_share_partials() -> None:
    identifiers = {
        ("es", "desk-openapp-finder-1"),
        ("es", "desk-openapp-mail-1"),
        ("en", "desk-openapp-finder-1"),
        ("en", "desk-openapp-calendar-1"),
    }
    selected = [task for task in requests() if (task.lang, task.id) in identifiers]
    routers: dict[str, Router] = {}
    expected: list[Result] = []
    for task in selected:
        if task.lang not in routers:
            routers[task.lang] = router(task.lang)
        expected.append(_without_timing(check(task, routers[task.lang])))

    actual = [_without_timing(result) for result in measure(selected)]

    assert actual == expected
