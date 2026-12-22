from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.briefing import told
from runtime.historyprivacy import safe_controls_line
from runtime.progress.answered import MOST_NEW_TEXTS, REFUSED, SAID, hint
from runtime.progress.tracker import Progress
from runtime.request import user_message
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot

APP = {"name": "Shop", "bundle_id": "org.example.shop", "pid": 7}
PAY = Element(1, "AXButton", "button", "Pay", handle="pay")
FORM = ("Checkout", "Card Number", "Total 85")
BUSY = ("Checkout", "One moment")
DECLINED = "The card was declined. Choose another way to pay."


def screen(*texts: str) -> Snapshot:
    return Snapshot(dict(APP), "Shop", [PAY], texts=list(texts))


def history_of(*reads: Snapshot, line: str = "press #1") -> list[str]:
    """The history once a line ran on the first of these reads and the others came after it."""
    history: list[str] = []
    progress = Progress(Report(lang="en", transcript="pay for it"), history, None)
    progress.observe(reads[0])
    history.append(line)
    progress.applied(parse_line(line), reads[0], entry=0)
    for read in reads[1:]:
        progress.observe(read)

    return history


def test_a_refusal_that_comes_some_reads_after_the_step_is_the_last_thing_the_history_says() -> None:
    history = history_of(screen(*FORM), screen(*BUSY), screen(*FORM, DECLINED))

    assert told(history)[-1] == f'{SAID}"{DECLINED}"'


def test_the_same_refusal_is_told_again_when_it_comes_back_after_another_try() -> None:
    history = history_of(screen(*FORM, DECLINED), screen(*BUSY), screen(*FORM, DECLINED))

    assert told(history)[-1] == f'{SAID}"{DECLINED}"'


def test_a_refusal_stands_out_when_the_whole_view_is_another_one() -> None:
    view = [f"a line of the new view {letter * 3}" for letter in "abcdefgh"]
    history = history_of(screen(*FORM), screen(*view, "No se pudo autorizar el pago"))

    assert history[-1] == f'{SAID}"No se pudo autorizar el pago"'


def test_a_whole_new_view_with_no_refusal_is_not_quoted() -> None:
    view = [f"a line of the new view {letter * 3}" for letter in "abcdefgh"]

    assert len(view) > MOST_NEW_TEXTS
    assert not [line for line in history_of(screen(*FORM), screen(*view)) if line.startswith(SAID)]


def test_what_a_step_is_already_told_to_have_brought_up_is_not_told_twice() -> None:
    history = history_of(screen(*FORM), screen(*FORM, "Your order is ready"))

    assert "brought up: Your order is ready" in history[0]
    assert not [line for line in history if line.startswith(SAID)]


def test_a_figure_that_goes_on_is_no_message() -> None:
    history = history_of(screen("The page opens in 9 seconds"), screen("The page opens in 8 seconds"))

    assert not [line for line in history if line.startswith(SAID)]


@pytest.mark.parametrize("message", [
    DECLINED, "Enter a valid stop price.", "Your session couldn’t be saved", "La fecha no es válida",
    "No se pudo completar la reserva", "Online payments are temporarily unavailable"])
def test_a_planner_is_told_what_to_do_about_a_refusal_while_it_is_shown(message: str) -> None:
    refused = screen(*FORM, message)
    history = history_of(screen(*FORM), screen(*BUSY), refused)

    assert user_message("en", "pay for it", refused, history).endswith(REFUSED)
    assert hint(history, screen(*FORM)) == ""


@pytest.mark.parametrize("question", [
    ("“photo.jpg” already exists. Do you want to replace it?", "A file with this name already exists in the folder."),
    ("“foto.jpg” ya existe. ¿Querés reemplazarlo?", "Ya existe un archivo con este nombre en la carpeta.")])
def test_a_window_that_asks_whether_to_go_on_is_no_refusal_to_go_around(question: tuple[str, str]) -> None:
    asked = screen(*FORM, *question)
    history = history_of(screen(*FORM), asked)

    assert history[-1].startswith(SAID) and hint(history, asked) == ""


def test_nothing_is_said_after_the_request_when_the_message_refuses_nothing() -> None:
    kept = screen(*FORM, "We are getting your order ready")
    history = history_of(screen(*FORM), screen(*BUSY), kept)

    assert history[-1].startswith(SAID) and hint(history, kept) == ""


def test_a_planner_that_only_sees_controls_is_not_told_the_message() -> None:
    assert safe_controls_line(f'{SAID}"{DECLINED}"') is None
