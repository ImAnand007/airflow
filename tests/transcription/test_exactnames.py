import pytest

from runtime.proper import Corrected, Hearing, ProperLimits, correct


@pytest.mark.parametrize("heard,names", [
    ("Carlo", ("Carla", "Carlo")),
    ("Café Luna", ("Cafe Luna", "Cafe Lune")),
    ("New Haven", ("New Haven", "Haven", "Raven")),
    ("Carlo Silva", ("Carlo Silva", "Carla")),
])
def test_a_grounded_name_survives_nearby_spellings(heard: str, names: tuple[str, ...]) -> None:
    assert correct(Hearing(heard, "en", names), ProperLimits(True, 4)) == Corrected(heard)


def test_do_not_correct_dictation_without_local_protection_rules() -> None:
    heard = "écris Carlo"
    assert correct(Hearing(heard, "fr", ("Carla",)), ProperLimits(True, 4)) == Corrected(heard)
