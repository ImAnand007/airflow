from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import yaml

from runtime import lang as L, me
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import DONE, Result
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.proper import Correction, Hearing, ProperLimits, configured_limits, correct, limits_from
from runtime.safety import StopFlag
from runtime.session import Report

LIMITS = ProperLimits(enabled=True, min_letters=4)
KNOWN = frozenset({"busca", "vuelos", "abri", "la", "app", "manda", "un", "saludo"})


# ------------------------------------------------------------------ the correction itself
def test_a_misheard_name_is_put_back_from_the_window() -> None:
    result = correct(Hearing("buscá vuelos a Baliroche", "es", ("Bariloche",), KNOWN), LIMITS)

    assert result.text == "buscá vuelos a Bariloche"
    assert result.corrections == (Correction("Baliroche", "Bariloche"),)


def test_a_word_that_is_already_a_command_is_not_rewritten() -> None:
    result = correct(Hearing("abrí la app", "es", ("Abril",), frozenset({"abri"})), LIMITS)

    assert result.text == "abrí la app"
    assert result.corrections == ()


@pytest.mark.parametrize("text, code, name", [
    ("creá un documento en el editor", "es", "Documentos"), ("make a document in the editor", "en", "Documents"),
    ("mostrame las fotos", "es", "Foto"),
])
def test_the_singular_or_the_plural_of_a_name_was_not_misheard(text: str, code: str, name: str) -> None:
    assert correct(Hearing(text, code, (name,)), LIMITS).text == text


def test_an_unknown_word_is_left_as_it_was_heard() -> None:
    assert correct(Hearing("mandá un saludo", "es", ("Bariloche",), KNOWN), LIMITS).text == "mandá un saludo"


def test_a_word_that_matches_two_names_is_reported_and_left_alone() -> None:
    result = correct(Hearing("buscá Baliroche", "es", ("Bariloche", "Balirochi"), KNOWN), LIMITS)

    assert result.text == "buscá Baliroche"
    assert result.ambiguous == ("Baliroche",)


def test_a_name_of_more_than_one_word_is_put_back() -> None:
    result = correct(Hearing("abrí San Carlos de Baliroche", "es", ("San Carlos de Bariloche",), KNOWN), LIMITS)

    assert result.text == "abrí San Carlos de Bariloche"


def test_a_domain_name_is_matched_word_by_word() -> None:
    result = correct(Hearing("open ches.com", "en", ("chess.com",), frozenset()), LIMITS)

    assert result.text == "open chess.com"


def test_a_word_shorter_than_the_minimum_is_left_alone() -> None:
    assert correct(Hearing("abrí Ada", "es", ("Adan",), frozenset()), LIMITS).text == "abrí Ada"


def test_english_names_are_put_back_too() -> None:
    hearing = Hearing("search flights to Baliroche", "en", ("Bariloche",), frozenset({"search", "flights", "to"}))

    assert correct(hearing, LIMITS).text == "search flights to Bariloche"


# ------------------------------------------------------------------ the places a word is never rewritten
def test_a_name_inside_dictated_text_is_left_alone() -> None:
    text = "escribí una nota que diga Baliroche"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_name_after_a_clause_boundary_is_still_rewritten() -> None:
    result = correct(Hearing("escribí hola y buscá Baliroche", "es", ("Bariloche",), KNOWN), LIMITS)

    assert result.text == "escribí hola y buscá Bariloche"


def test_a_multi_word_opener_does_not_reach_into_the_next_clause() -> None:
    result = correct(Hearing("open make, a note", "en", ("Maker",), frozenset()), LIMITS)

    assert result.text == "open Maker, a note"


def test_a_name_in_a_recipient_is_left_alone() -> None:
    text = "enviá un mail a Baliroche"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_name_in_an_address_is_left_alone() -> None:
    text = "abrí Baliroche punto com"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_name_inside_a_multi_word_address_clause_is_left_alone() -> None:
    text = "abrí Baliroche sitio web"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_name_in_a_password_is_left_alone() -> None:
    text = "la clave es Baliroche"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_name_in_a_permission_is_left_alone() -> None:
    text = "permitir Baliroche"

    assert correct(Hearing(text, "es", ("Bariloche",), KNOWN), LIMITS).text == text


def test_a_value_placeholder_is_left_alone() -> None:
    result = correct(Hearing("{secret.1} Baliroche", "en", ("Bariloche",), frozenset()), LIMITS)

    assert result.text == "{secret.1} Bariloche"


# ------------------------------------------------------------------ the bounds and the data
def test_the_limits_are_read_from_the_settings() -> None:
    limits = limits_from({"enabled": True, "min_letters": 6})

    assert (limits.enabled, limits.min_letters) == (True, 6)


def test_a_missing_section_turns_correction_off() -> None:
    result = correct(Hearing("buscá Baliroche", "es", ("Bariloche",), KNOWN), limits_from({}))

    assert result.text == "buscá Baliroche"


def test_the_product_turns_correction_on_with_the_shipped_settings() -> None:
    limits = configured_limits()

    assert limits.enabled and limits.min_letters >= 3


def test_both_languages_name_every_place_a_word_is_never_rewritten() -> None:
    with open(os.path.join(L.ROOT, "data", "proper.yaml"), encoding="utf-8") as stream:
        packs = yaml.safe_load(stream)

    for code in ("es", "en"):
        for category in ("dictation", "recipient", "address", "password", "trust"):
            assert packs[code][category], (code, category)


# ------------------------------------------------------------------ the speech path uses it
class FakeReader:
    elapsed = 0.0

    def front(self) -> dict[str, str]:
        """Return a synthetic front application."""
        return {"name": "Chrome", "bundle_id": "com.google.Chrome"}

    def pump(self, seconds: float) -> None:
        """Advance the fake clock without waiting."""
        self.elapsed += seconds


class FakeExecutor:
    def __init__(self) -> None:
        self.stop = StopFlag()
        self.dry_run = False
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        """Record a submitted action without touching the host."""
        self.ran.append(action.line())

        return Result(DONE, action.line())


class FakeSession:
    def __init__(self) -> None:
        self.reader = FakeReader()
        self.brain = object()

    def handle(self, transcript: str, lang: str, **options: object) -> Report:
        """Record planner requests."""
        return Report(lang=lang, transcript=transcript)


@pytest.fixture
def command() -> Iterator[LiveCommand]:
    """Route real transcripts with synthetic host and planner interfaces."""
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **options: None)
    live = LiveCommand(FakeSession(), FakeExecutor(), router=router, log=lambda *_: None,
                       decide=lambda *_: None, vault_factory=lambda: me.Vault(profile_data={}))
    try:
        yield live
    finally:
        live.close()


def test_the_window_name_is_put_back_before_the_search_is_made(command: LiveCommand) -> None:
    command.start()
    command.pre_snap = Snapshot(app={"name": "Chrome"}, window="Bariloche - Wikipedia")
    command.pre_names = command._grounded_names_of(command.pre_snap)

    report = command.finish("buscá vuelos a Baliroche", "es")

    assert report.transcript == "buscá vuelos a Bariloche"
    assert any("Bariloche" in action["line"] for action in report.actions)


def test_a_window_that_shows_no_name_changes_nothing(command: LiveCommand) -> None:
    command.start()
    command.pre_snap = Snapshot(app={"name": "Chrome"}, window="Nueva pestaña")
    command.pre_names = command._grounded_names_of(command.pre_snap)

    report = command.finish("buscá vuelos a Baliroche", "es")

    assert report.transcript == "buscá vuelos a Baliroche"
