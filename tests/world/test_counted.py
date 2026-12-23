from __future__ import annotations

from runtime.actions import Action
from runtime.repeated import run_times
from runtime.result import DONE, FAILED, STALE, Result
from runtime.snapshot import Snapshot

from .mac import Mac, field, run_new, screen

INTERRUPTED_AFTER = 3


class Interrupted(Mac):
    """A Mac that sends each press of a line by itself, and shows something else once, after a few of them."""

    def __init__(self, first: Snapshot) -> None:
        super().__init__(first)
        self.pressed = 0
        self.is_interrupted = False

    def run(self, action: Action, snap: Snapshot | None, lang_code: str) -> Result:
        return run_times(self, action, lambda: self._press(action))

    def _press(self, action: Action) -> Result:
        if self.pressed == INTERRUPTED_AFTER and not self.is_interrupted:
            self.is_interrupted = True
            return Result(STALE, action.line(), "the window or tab changed since the screen was read")

        self.pressed += 1

        return Result(DONE, action.line())


def test_a_counted_key_of_a_skill_that_was_cut_short_is_not_sent_again_from_the_start() -> None:
    mac = Interrupted(screen(field('textarea "Body"')))

    outcome = run_new(mac, "key down x5")

    assert mac.pressed == INTERRUPTED_AFTER
    assert outcome.result.status == FAILED and "it ran 3 of 5 times" in outcome.result.detail
