import pytest

from runtime.hearing import check_destination
from tests.routing.test_destinations import assistant as assistant
from tests.routing.test_routing import Commands
from transcription.second import SecondOpinion


class Rehear:
    def __init__(self, heard: str) -> None:
        self.heard = heard
        self.names: list[str] = []

    def retry_names(self, chunks: list, names: list[str]) -> str:
        self.names.extend(names)
        return self.heard


def test_recognizing_the_verb_does_not_disable_recovery(assistant: Commands) -> None:
    backend = Rehear("open Spotify")
    second = SecondOpinion(assistant.router.understood, ["en"], whole=lambda audio, code: "")
    heard = check_destination(assistant, second, [object()], "open Spodifly", "en", .47, backend)
    assert heard == ("open Spotify", "en")
    assert "spotify" in backend.names
    assistant.finish(*heard)
    assert assistant.ex.lines == ['open_url "https://open.spotify.com"']


@pytest.mark.parametrize("alternative", [
    "close Spotify", "open Safari", "open Spotify and close Mail", "do not open Spotify", "open Spodifly"
])
def test_retry_cannot_invent_a_different_command_or_target(assistant: Commands, alternative: str) -> None:
    second = SecondOpinion(assistant.router.understood, ["en"], whole=lambda audio, code: "")
    assert check_destination(assistant, second, [object()], "open Spodifly", "en", .42, Rehear(alternative)) is None


@pytest.mark.parametrize("text", ["open Spotify", "do not open Spotify", "type Spodifly", "search for Spodifly"])
def test_clear_commands_and_free_text_skip_recovery(assistant: Commands, text: str) -> None:
    second = SecondOpinion(assistant.router.understood, ["en"], whole=lambda audio, code: "")
    backend = Rehear("open Spotify")
    assert check_destination(assistant, second, [object()], text, "en", .98, backend) is None
    assert not backend.names


def test_language_detection_takes_precedence_over_an_unrelated_specialist() -> None:
    def understood(text: str, code: str) -> bool:
        return text in ("open Paint", "abrí Pages")

    opinion = SecondOpinion(understood, ["en"], whole=lambda audio, code: "open Paint",
                            identify=lambda audio: ("abrí Pages", "es"))
    assert opinion.better([object()], "неразборчиво", "ru") == ("abrí Pages", "es")


def test_multilingual_decoder_recovers_when_specialists_miss_the_command() -> None:
    def understood(text: str, code: str) -> bool:
        return code == "pt" and text == "abrir Atlas"

    second = SecondOpinion(understood, ["en", "es"], whole=lambda audio, code: "?",
                           identify=lambda audio: ("abrir Atlas", "pt"))
    assert second.better([object()], "?", "es") == ("abrir Atlas", "pt")
