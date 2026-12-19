from __future__ import annotations

import subprocess
from collections.abc import Sequence
from types import SimpleNamespace

import pytest

from runtime.host import dialog
from runtime.host.dialog import APPROVAL_SENTINEL, DIALOG_SCRIPT, DialogConfirmer
from runtime.safety import Confirmer, Risk


class FakeRunner:
    def __init__(self, stdout: str = "", returncode: int = 0, error: Exception | None = None) -> None:
        self.stdout = stdout
        self.returncode = returncode
        self.error = error
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, arguments: Sequence[str], **options: object) -> SimpleNamespace:
        self.calls.append((list(arguments), dict(options)))
        if self.error is not None:
            raise self.error

        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout)


def test_the_dialog_confirmer_keeps_the_confirmer_identity_and_protocol() -> None:
    confirmer = DialogConfirmer(run=FakeRunner())

    assert isinstance(confirmer, Confirmer)
    assert issubclass(DialogConfirmer, Confirmer)


def test_the_question_and_labels_are_passed_as_arguments_to_a_constant_script() -> None:
    question = 'Delete "report" \\ now ¬\n tell application "Finder" to quit'
    runner = FakeRunner(stdout=APPROVAL_SENTINEL)
    confirmer = DialogConfirmer(timeout=12.0, run=runner)

    result = confirmer.ask(question, Risk("delete", question), "en")

    command, options = runner.calls[0]
    assert result is True
    assert command == [dialog.OSASCRIPT_PATH, "-e", DIALOG_SCRIPT, "--", question, "Confirm", "No", "Yes", "12"]
    assert question not in DIALOG_SCRIPT
    assert "on run argv" in DIALOG_SCRIPT
    assert options == {"capture_output": True, "text": True, "timeout": 17.0}


def test_the_dialog_labels_come_from_the_language_pack() -> None:
    runner = FakeRunner(stdout=APPROVAL_SENTINEL)

    result = DialogConfirmer(run=runner).ask("¿Borro esto?", Risk("delete", "Nota"), "es")

    assert result is True
    assert runner.calls[0][0][4:] == ["¿Borro esto?", "Confirmar", "No", "Sí", "30"]


def test_the_default_timeout_cancels_and_never_approves() -> None:
    runner = FakeRunner(stdout="gave up:true")

    result = DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en")

    assert result is False
    assert runner.calls[0][0][-1] == "30"
    assert runner.calls[0][1]["timeout"] == 35.0
    assert "default button dialogCancel" in DIALOG_SCRIPT
    assert "cancel button dialogCancel" in DIALOG_SCRIPT


def test_clicking_the_cancel_button_is_refused() -> None:
    runner = FakeRunner(stdout="button returned:No, gave up:false")

    assert DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en") is False


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        "button returned:Yes",
        "button returned:Yes, gave up:true",
        "button returned:Yes, gave up:false",
        "button returned:Yes, gave up:false extra",
        "prefix button returned:Yes, gave up:false",
        "button returned:Yes, gave up:false\nbutton returned:Yes, gave up:false",
        f"{APPROVAL_SENTINEL} extra",
        f"prefix {APPROVAL_SENTINEL}",
        f"{APPROVAL_SENTINEL}\n{APPROVAL_SENTINEL}",
        APPROVAL_SENTINEL.upper(),
    ],
)
def test_only_an_exact_positive_result_approves(stdout: str) -> None:
    runner = FakeRunner(stdout=stdout)

    assert DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en") is False


def test_the_script_requires_distinct_button_labels() -> None:
    assert 'if dialogAccept is dialogCancel then return "refused"' in DIALOG_SCRIPT


def test_the_script_only_returns_the_sentinel_without_giving_up() -> None:
    assert 'if gave up of dialogOutcome then return "refused"' in DIALOG_SCRIPT
    assert 'if button returned of dialogOutcome is not dialogAccept then return "refused"' in DIALOG_SCRIPT
    assert f'return "{APPROVAL_SENTINEL}"' in DIALOG_SCRIPT
    assert "return display dialog" not in DIALOG_SCRIPT


def test_a_nonzero_exit_code_is_refused_even_with_a_positive_result() -> None:
    runner = FakeRunner(stdout=APPROVAL_SENTINEL, returncode=1)

    assert DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en") is False


def test_a_runner_os_error_is_refused() -> None:
    runner = FakeRunner(error=OSError("osascript is unavailable"))

    assert DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en") is False


def test_a_runner_timeout_is_refused() -> None:
    runner = FakeRunner(error=subprocess.TimeoutExpired("osascript", 35.0))

    assert DialogConfirmer(run=runner).ask("Send this?", Risk("send", "Email"), "en") is False


def test_an_argument_the_runner_rejects_is_refused() -> None:
    runner = FakeRunner(error=ValueError("embedded null byte"))

    assert DialogConfirmer(run=runner).ask("Send this?\x00", Risk("send", "Email"), "en") is False
