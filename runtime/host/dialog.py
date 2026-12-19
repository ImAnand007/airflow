from __future__ import annotations

import subprocess
from collections.abc import Sequence
from typing import Protocol

from .. import lang
from ..safety import Confirmer, Risk

OSASCRIPT_PATH = "/usr/bin/osascript"
DIALOG_TIMEOUT_IN_SECONDS = 30.0
TIMEOUT_GRACE_IN_SECONDS = 5.0
APPROVAL_SENTINEL = "freefall-dialog-approved"
DIALOG_SCRIPT = """on run argv
    set dialogQuestion to item 1 of argv
    set dialogTitle to item 2 of argv
    set dialogCancel to item 3 of argv
    set dialogAccept to item 4 of argv
    set dialogTimeout to (item 5 of argv) as integer
    if dialogAccept is dialogCancel then return "refused"
    set dialogOutcome to display dialog dialogQuestion ¬
        with title dialogTitle ¬
        buttons {dialogCancel, dialogAccept} ¬
        default button dialogCancel ¬
        cancel button dialogCancel ¬
        with icon caution ¬
        giving up after dialogTimeout
    if gave up of dialogOutcome then return "refused"
    if button returned of dialogOutcome is not dialogAccept then return "refused"
    return "freefall-dialog-approved"
end run
"""


class DialogResult(Protocol):
    @property
    def returncode(self) -> int:
        """Exit code reported by the script process."""
        ...

    @property
    def stdout(self) -> str:
        """Standard output reported by the script process."""
        ...


class DialogRunner(Protocol):
    def __call__(self, arguments: Sequence[str], *, capture_output: bool, text: bool,
                 timeout: float) -> DialogResult:
        """Run the dialog command and return its completed process."""
        ...


class DialogConfirmer(Confirmer):
    def __init__(self, timeout: float = DIALOG_TIMEOUT_IN_SECONDS, run: DialogRunner = subprocess.run) -> None:
        self.timeout = timeout
        self._run = run

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Approve only when the user clicks the explicit positive button."""
        pack = lang.load(lang_code)
        title = str(pack.confirm.get("title", ""))
        cancel = str(pack.confirm.get("button_no", "Cancel"))
        accept = str(pack.confirm.get("button_yes", "OK"))
        command = _command(question, title, cancel, accept, self.timeout)
        try:
            process = self._run(command, capture_output=True, text=True,
                                timeout=self.timeout + TIMEOUT_GRACE_IN_SECONDS)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return False

        return _is_approved(process)


def _command(question: str, title: str, cancel: str, accept: str, timeout: float) -> list[str]:
    return [OSASCRIPT_PATH, "-e", DIALOG_SCRIPT, "--", question, title, cancel, accept, str(int(timeout))]


def _is_approved(process: DialogResult) -> bool:
    if process.returncode != 0:
        return False

    return process.stdout.strip() == APPROVAL_SENTINEL
