from benchmark.challenges.desktop import router
from benchmark.challenges.quick import check, requests


def test_offline_question_cases_pass_the_quick_rules() -> None:
    """Every question-family fixture resolves with the offline fake router."""
    cases = [task for task in requests() if task.family == "question"]
    results = [check(task, router(task.lang)) for task in cases]

    assert cases and all(result.ok and not result.early_conflict for result in results)
