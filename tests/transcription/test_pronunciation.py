import pytest

from runtime.hearing import check_destination
from tests.routing.test_destinations import assistant as assistant
from tests.routing.test_routing import Commands
from transcription.second import SecondOpinion


class Hearing:
    def __init__(self, best: float = -3.0, rival: float = -17.0) -> None:
        self.best = best
        self.rival = rival
        self.calls = 0

    def __call__(self, chunks: list, code: str) -> str:
        return ""

    def scores(self, chunks: list, code: str, phrases: list[str]) -> list[float]:
        self.calls += 1
        assert phrases[0].casefold().startswith(("open ", "abrí "))
        return [-4.0] + [self.best if "pages" in phrase.casefold() else self.rival for phrase in phrases[1:]]


@pytest.mark.parametrize(("text", "code"), [("open Pay Jess", "en"), ("abrí Peiges", "es")])
def test_acoustic_evidence_can_recover_a_broken_name(assistant: Commands, text: str, code: str) -> None:
    hearing = Hearing()
    second = SecondOpinion(assistant.router.understood, [code], whole=hearing)
    fixed = check_destination(assistant, second, [object()], text, code, .4)
    assert fixed and hearing.calls == 1
    assistant.ex.last_opened = None
    assistant.finish(*fixed)
    assert assistant.ex.lines == ['open_app "Pages"']


@pytest.mark.parametrize(("best", "rival"), [(-9.5, -10), (-32, -55), (float("nan"), -10), (3, -10)])
def test_invalid_weak_and_tied_evidence_cannot_launch(assistant: Commands, best: float, rival: float) -> None:
    hearing = Hearing(best, rival)
    second = SecondOpinion(assistant.router.understood, ["en"], whole=hearing)
    assert check_destination(assistant, second, [object()], "open Pay Jess", "en", .2) is None
    assert hearing.calls == 1


@pytest.mark.parametrize("text", [
    "don't open Pages", "open Pages", "open Pages and type hello", "type Pay Jess", "search for Pay Jess",
])
def test_name_comparison_cannot_invent_an_intent(assistant: Commands, text: str) -> None:
    hearing = Hearing()
    second = SecondOpinion(assistant.router.understood, ["en"], whole=hearing)
    assert check_destination(assistant, second, [object()], text, "en", .95) is None
    assert not hearing.calls


def test_a_visible_entry_blocks_external_recovery(assistant: Commands) -> None:
    from tests.routing.test_visible import sidebar

    assistant.snapshot.add([sidebar("Pay Jess", 4)])
    assistant.pre_snap = assistant._read_fresh()
    hearing = Hearing()
    second = SecondOpinion(assistant.router.understood, ["en"], whole=hearing)
    assert check_destination(assistant, second, [object()], "open Pay Jess", "en", .5) is None
    assert not hearing.calls


def test_rejected_acoustic_comparison_never_forces_a_second_guess(assistant: Commands) -> None:
    class Backend:
        def retry_names(self, chunks: list, names: list[str]) -> str:
            raise AssertionError("repeated recognition after acoustic rejection")

    second = SecondOpinion(assistant.router.understood, ["en"], whole=Hearing(-30, -40))
    assert check_destination(assistant, second, [object()], "open Paaages", "en", .3, Backend()) is None


def test_an_app_label_is_not_an_instruction(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"pages": "/Pages.app", "pages;exit": "/Pages;exit.app"}
    comparison = prepare(assistant.router, "open Pay Jess", "en")
    assert comparison and all("exit" not in phrase for phrase in comparison.phrases)


def test_a_strong_literal_name_fragmented_into_tokens_skips_the_second_model(assistant: Commands) -> None:
    hearing = Hearing()
    second = SecondOpinion(assistant.router.understood, ["en"], whole=hearing)
    assert check_destination(assistant, second, [object()], "open Pages", "en", .61, token_floor=.87) is None
    assert not hearing.calls


def test_strong_fragments_do_not_exempt_a_misspelling(assistant: Commands) -> None:
    hearing = Hearing()
    second = SecondOpinion(assistant.router.understood, ["en"], whole=hearing)
    check_destination(assistant, second, [object()], "open Pay Jess", "en", .61, token_floor=.87)
    assert hearing.calls == 1


def test_shared_prefix_cannot_outvote_a_different_ending(assistant: Commands) -> None:
    from runtime.pronunciation import prepare

    assistant.router._apps_index = lambda: {"solar portal": "/Solar Portal.app", "comet": "/Comet.app"}
    comparison = prepare(assistant.router, "open solar plane", "en")
    assert comparison is None or not comparison.select([-11, -5, -20])


def test_disabled_second_hearings_cannot_load_a_model() -> None:
    hearing = Hearing()
    second = SecondOpinion(lambda text, code: True, [], whole=hearing)
    assert second.score_names([object()], "es", ["a", "b"]) == []
    assert not hearing.calls


def test_an_explicit_language_cannot_score_other_languages() -> None:
    hearing = Hearing()
    second = SecondOpinion(lambda text, code: True, ["es"], whole=hearing)
    assert second.score_names([object()], "en", ["a", "b"]) == []
    assert not hearing.calls


def test_a_missing_optional_model_keeps_the_original_path(assistant: Commands) -> None:
    class Missing(Hearing):
        def scores(self, chunks: list, code: str, phrases: list[str]) -> list[float]:
            raise FileNotFoundError("local model unavailable")

    second = SecondOpinion(assistant.router.understood, ["en"], whole=Missing())
    assert check_destination(assistant, second, [object()], "open Pages", "en", .4) is None
    assert not assistant.hearing_question


def test_matching_an_app_cannot_discard_a_spoken_qualifier(assistant: Commands) -> None:
    class ShortName(Hearing):
        def scores(self, chunks: list, code: str, phrases: list[str]) -> list[float]:
            return [-4.0] + [-1.0 if phrase.endswith(" Mail.") else -20.0 for phrase in phrases[1:]]

    second = SecondOpinion(assistant.router.understood, ["es"], whole=ShortName())
    assert check_destination(assistant, second, [object()], "abrí el e mail", "es", .86) is None
    assert assistant.hearing_question
