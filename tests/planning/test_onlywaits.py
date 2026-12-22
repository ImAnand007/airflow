from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.judging.completion import NOTHING_DONE
from runtime.lang import document
from runtime.longtask import AutomaticTurns
from runtime.progress.waiting import only_waits
from runtime.session import Report
from runtime.snapshot import Snapshot
from tests.support.progress_fakes import Replay

BEFORE = "Downloading 80%"
AFTER = "Downloaded"
WAITED_THEN_DONE = ["wait", "wait", "done", "done"]


class Downloading(Replay):
    """A screen that changes by itself after two reads."""

    def __init__(self, later: str, replies: list[str]) -> None:
        super().__init__([[BEFORE]], replies)
        self.later, self.reads = later, 0

    def _read_front(self, heard: object) -> Snapshot:
        self.reads += 1

        return replace(super()._read_front(heard), texts=[BEFORE if self.reads <= 2 else self.later])


def ask(request: str, language: str, later: str = AFTER, replies: list[str] | None = None) -> Report:
    session = Downloading(later, replies or WAITED_THEN_DONE)

    return session.handle(request, language, max_rounds=AutomaticTurns(12))


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "wait until the download finishes"),
    ("es", "esperá hasta que termine la descarga"),
])
def test_a_request_that_only_waits_is_done_once_the_wait_is_over(language: str, request_text: str) -> None:
    report = ask(request_text, language)

    assert report.finished and not report.error


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "wait until the download finishes so you can open it"),
    ("en", "wait until Ana answers reply hi"),
    ("es", "esperá a que termine la descarga e instalala"),
])
def test_a_request_that_also_asks_for_an_action_is_not_done_by_waiting(language: str, request_text: str) -> None:
    report = ask(request_text, language)

    assert report.error == NOTHING_DONE and not report.finished


def test_a_wait_that_saw_nothing_change_is_not_done() -> None:
    report = ask("wait until the download finishes", "en", later=BEFORE)

    assert report.error == NOTHING_DONE and not report.finished


def test_a_done_with_no_wait_before_it_is_not_done_because_the_screen_moved() -> None:
    session = Downloading(AFTER, ["done", "done"])
    session.reads = 1

    report = session.handle("wait until the download finishes", "en", max_rounds=AutomaticTurns(12))

    assert session.reads > 2
    assert report.error == NOTHING_DONE and not report.finished


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "Wait until the download finishes."),
    ("en", "please wait till my video is done, thanks"),
    ("en", "wait for the download to finish"),
    ("en", "wait until it’s done"),
    ("en", "wait until someone answers"),
    ("es", "Esperá a que termine la descarga."),
    ("es", "esperar a que la descarga termine, por favor"),
    ("es", "espera que cargue la página"),
    ("es", "che, esperá hasta que alguien me responda"),
    ("es", "esperá a que esté lista la actualización"),
])
def test_a_request_made_only_of_the_words_of_a_wait_only_waits(language: str, request_text: str) -> None:
    assert only_waits(request_text, language)


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "wait until the download finishes and open it"),
    ("en", "wait until the download finishes, open it"),
    ("en", "wait until the download finishes to open it"),
    ("en", "wait until the download finishes then"),
    ("en", "wait until the download finishes reply"),
    ("en", "wait until it finishes download"),
    ("en", "wait for the video to finish the call"),
    ("en", "wait for the download"),
    ("en", "wait for the call to answer"),
    ("en", "wait until you finish the download"),
    ("en", "don't wait until the download finishes"),
    ("en", "open the file and wait until it loads"),
    ("en", "play until the video ends"),
    ("en", "wait"),
    ("en", ""),
    ("es", "esperá a que termine la descarga y abrila"),
    ("es", "esperá a que termine la descarga instalala"),
    ("es", "esperá a que termine la descarga para abrirla"),
    ("es", "esperá a que termine la descarga así la abrís"),
    ("es", "esperá a que termine la descarga y avisame"),
    ("es", "esperá a que termine abrila"),
    ("es", "esperá a que termine descarga"),
    ("es", "esperá a que termine el video descarga"),
    ("es", "esperá a que cargue responda"),
    ("es", "no esperes a que termine la descarga"),
    ("es", "esperá la descarga"),
])
def test_a_request_with_any_other_word_or_order_may_ask_for_more(language: str, request_text: str) -> None:
    assert not only_waits(request_text, language)


@pytest.mark.parametrize("language", ["en", "es"])
def test_no_joining_word_belongs_to_a_wait(language: str) -> None:
    joins = document(language)["fast"]["conjunctions"]
    wait = {"en": "wait until the download finishes", "es": "esperá a que termine la descarga"}[language]

    assert not any(only_waits(f"{wait} {join} {wait}", language) or only_waits(f"{wait} {join}", language)
                   for join in joins)


@pytest.mark.parametrize("language", ["pt", "auto", "xx", ""])
def test_a_language_that_lists_no_words_for_a_wait_keeps_asking_for_an_action(language: str) -> None:
    assert not only_waits("wait until the download finishes", language)
