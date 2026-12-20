import pytest

from runtime import hearing
from tests.routing.test_destinations import assistant as assistant
from tests.routing.test_routing import Commands
from transcription.second import SecondOpinion


class Listener:
    def __init__(self, answer: str, score: float = -3.0) -> None:
        self.answer = answer
        self.score = score
        self.comparisons = 0

    def __call__(self, chunks: list, code: str) -> str:
        return self.answer

    def scores(self, chunks: list, code: str, phrases: list[str]) -> list[float]:
        self.comparisons += 1
        return [-8.0] + [self.score if phrase.endswith(" Pages.") else -30.0 for phrase in phrases[1:]]


@pytest.mark.parametrize("answer", ["abrí Peiges", "abrípe iges"])
def test_recovered_verb_still_checks_the_name_against_audio(assistant: Commands, answer: str) -> None:
    listener = Listener(answer)
    second = SecondOpinion(assistant.router.understood, ["es"], whole=listener)
    fixed = hearing.rehear(assistant, second, [object()], "arvi peiges", "es")

    assert fixed == ("Abrí Pages", "es")
    assert listener.comparisons == 1


@pytest.mark.parametrize("answer", ["no abrir Pages", "buscá Peiges", "abrí Peiges y cerrá Paint", "abrí Paint"])
def test_second_pass_does_not_rewrite_other_intents(assistant: Commands, answer: str) -> None:
    listener = Listener(answer)
    second = SecondOpinion(assistant.router.understood, ["es"], whole=listener)
    hearing.rehear(assistant, second, [object()], "arvi peiges", "es")

    assert not listener.comparisons


def test_a_fused_verb_requires_strong_evidence(assistant: Commands) -> None:
    second = SecondOpinion(assistant.router.understood, ["es"], whole=Listener("abrípe iges", -14.0))
    fixed = hearing.rehear(assistant, second, [object()], "arvi peiges", "es")

    assert fixed is None or fixed[0] != "Abrí Pages"


def test_both_name_rankings_must_agree_to_recover_a_rare_spelling(assistant: Commands) -> None:
    second = SecondOpinion(assistant.router.understood, ["en"], whole=Listener("", -17.0))
    fixed = hearing.check_destination(assistant, second, [object()], "open Paiges", "en", .5)

    assert fixed == ("Open Pages", "en")
    mismatch = hearing.check_destination(assistant, second, [object()], "open Paent", "en", .5)
    assert mismatch is None


def test_empty_first_destination_blocks_accidental_follow_up(assistant: Commands) -> None:
    second = SecondOpinion(assistant.router.understood, ["es"], whole=Listener(""))
    hearing.check_destination(assistant, second, [object()], "abrí y bajá", "es", .9)

    assert assistant.hearing_question


def test_rehearing_respects_a_matching_control(assistant: Commands) -> None:
    from tests.routing.test_visible import sidebar

    assistant.snapshot.add([sidebar("Peiges", 4)])
    assistant.pre_snap = assistant._read_fresh()
    listener = Listener("abrí Peiges")
    second = SecondOpinion(assistant.router.understood, ["es"], whole=listener)

    assert hearing.rehear(assistant, second, [object()], "arvi peiges", "es") == ("abrí Peiges", "es")
    assert listener.comparisons == 0


def test_exact_installed_name_can_be_scored_even_when_it_also_names_a_site(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"zoom": "/Zoom.app", "mail": "/Mail.app"}
    comparison = prepare(assistant.router, "open Zoom", "en")

    assert comparison and comparison.candidates[0].name == "zoom"


def test_two_pass_support_requires_the_first_pass_to_supply_the_missing_ending(assistant: Commands) -> None:
    from runtime.pronunciation import replay_comparison

    assistant.router._apps_index = lambda: {"cloudbeam": "/CloudBeam.app", "silver": "/Silver.app"}
    corrected = replay_comparison(assistant.router, "open cloud house", "en", "often loud beam")
    unrelated = replay_comparison(assistant.router, "open cloud house", "en", "often cloud house")

    assert corrected and corrected.candidates[0].name == "cloudbeam"
    assert not unrelated


def test_unresolved_replay_does_not_fall_through_to_unrelated_screen_controls(assistant: Commands) -> None:
    listener = Listener("abrí Pazorama")
    second = SecondOpinion(assistant.router.understood, ["es"], whole=listener)
    hearing.rehear(assistant, second, [object()], "avery pass orama", "es")

    assert assistant.hearing_question


def test_shared_stem_is_not_enough_when_the_last_syllable_changes(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"planet": "/Planet.app", "comet": "/Comet.app"}
    comparison = prepare(assistant.router, "open planar", "en")

    assert comparison is None or not comparison.select([-2.0, -30.0, -3.0])


def test_second_hearing_preserves_the_existing_site_resolver(assistant: Commands) -> None:
    listener = Listener("abrí Wikepedja")
    second = SecondOpinion(assistant.router.understood, ["es"], whole=listener)
    hearing.rehear(assistant, second, [object()], "avery weeky", "es")

    assert not assistant.hearing_question


def test_second_hearing_cannot_remove_a_spoken_qualifier(assistant: Commands) -> None:
    listener = Listener("open blue Pages")
    second = SecondOpinion(assistant.router.understood, ["en"], whole=listener)
    fixed = hearing.rehear(assistant, second, [object()], "hop and blue payjess", "en")

    assert fixed is None or fixed[0] != "Open Pages"


def test_a_verb_can_absorb_the_first_syllable_of_the_destination(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    comparison = prepare(assistant.router, "abripa ges", "es")
    assert comparison and comparison.candidates[0].name == "pages"
    assert comparison.candidates[0].support == 1.0


def test_single_word_ending_needs_acoustic_support_over_the_transcript(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"lumen": "/Lumen.app", "atlas": "/Atlas.app"}
    comparison = prepare(assistant.router, "open lumet", "en")
    assert comparison
    assert comparison.select([-12.0, -3.0, -25.0]) == "lumen"
    assert not comparison.select([-1.0, -5.0, -25.0])
    assert not comparison.select([-18.0, -12.0, -30.0])
    assert not comparison.select([-12.0, -3.0, -4.0])


def test_reconstructed_stem_also_requires_strong_evidence(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"lumen": "/Lumen.app", "atlas": "/Atlas.app"}
    comparison = prepare(assistant.router, "abrilu met", "es")
    assert comparison and comparison.candidates[0].divergent
    assert not comparison.select([-18.0, -12.0, -30.0])
    assert comparison.select([-12.0, -3.0, -25.0]) == "lumen"
