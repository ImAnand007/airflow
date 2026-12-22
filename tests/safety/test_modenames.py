import pytest

from runtime import negation


@pytest.mark.parametrize(("text", "code"), [
    ("activá no molestar", "es"), ("poné el modo no molestar", "es"), ("No molestar.", "es"),
    ("no molestar, por favor", "es"), ("desactivá el modo no molestar", "es"),
    ("activá no molestar por una hora", "es"), ("poné la compu en no molestar", "es"),
    ("activá no molestar y abrí Safari", "es"), ("activá do not disturb", "es"),
    ("turn on do not disturb", "en"), ("Do Not Disturb.", "en"), ("turn do not disturb on", "en"),
    ("turn off do not disturb mode", "en"), ("put my mac on do not disturb", "en"),
])
def test_the_name_of_the_mode_forbids_nothing(text: str, code: str) -> None:
    assert not negation.guard(text, code).holds
    assert not negation.should_wait(text, code)
    assert not negation.asks_within_limits(text, code)


@pytest.mark.parametrize(("text", "code"), [
    ("no actives el modo no molestar", "es"), ("activá no molestar no", "es"),
    ("no molestar a nadie", "es"), ("apagá no molestar a nadie", "es"),
    ("apagá la compu no molestar", "es"), ("abrí Slack y no molestar", "es"),
    ("silenciá todo, no molestar", "es"), ("activá no molestar y no abras Slack", "es"),
    ("no no molestar", "es"), ("no molestes", "es"),
    ("do not turn on do not disturb", "en"), ("do not disturb the build", "en"),
    ("stop do not disturb them", "en"), ("turn off the mac do not disturb", "en"),
    ("turn on do not disturb and do not open Slack", "en"),
])
def test_a_prohibition_beside_the_name_of_the_mode_still_holds(text: str, code: str) -> None:
    assert negation.guard(text, code).holds
    assert negation.should_wait(text, code)


@pytest.mark.parametrize(("text", "code"), [
    ("mandá el mensaje no molestar", "es"), ("activá no molestar y no borres nada", "es"),
    ("turn on do not disturb and don't delete anything", "en"),
])
def test_a_forbidden_risk_beside_the_name_of_the_mode_stays_dangerous(text: str, code: str) -> None:
    assert negation.guard(text, code).is_dangerous


def test_a_correction_keeps_the_name_of_the_mode_as_it_was_said() -> None:
    held = negation.guard("no, abrí Safari y activá no molestar", "es")

    assert not held.holds and held.corrected == "abrí Safari y activá no molestar"
