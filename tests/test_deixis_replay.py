import pytest

from benchmark.deixis import after, before, load_cases, make_router

CASES = load_cases()
MINIMUM_CASES = 24


def test_the_replay_set_has_enough_cases_in_both_languages():
    assert len(CASES) >= MINIMUM_CASES
    assert {case.lang for case in CASES} == {"es", "en"}
    assert len({case.id for case in CASES}) == len(CASES)


@pytest.mark.parametrize("case", [case for case in CASES if not case.known_miss], ids=lambda case: case.id)
def test_each_case_resolves_to_the_expected_lines(case):
    router = make_router()

    assert after(case, router) == (case.expect or before(case, router))


@pytest.mark.parametrize("case", [case for case in CASES if case.known_miss], ids=lambda case: case.id)
def test_a_known_miss_goes_where_it_goes_today_instead_of_to_a_wrong_element(case):
    router = make_router()

    assert after(case, router) == before(case, router)


def test_today_the_rules_resolve_none_of_the_pointing_cases():
    router = make_router()

    assert not any(before(case, router) == case.expect for case in CASES if case.expect)
