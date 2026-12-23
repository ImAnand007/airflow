from dataclasses import dataclass

from .effects import Effect

DONE, FAILED, STALE, REFUSED, STOPPED, DRY, NOOP = "done", "failed", "stale", "refused", "stopped", "dry_run", "noop"

TIMED = "timed"     # the fallback of a line sent at its moment, which means nothing without the others of its reply


@dataclass
class Result:
    status: str
    action: str
    detail: str = ""
    fallback: str | None = None
    risk: str | None = None
    ms: float = 0.0
    label: str = ""
    app: str = ""
    target_app: str = ""     # the app this action worked in, for the line that follows it
    new_tab: bool = False    # open_url only: a new tab was created and read back
    effect: Effect | None = None
    note: tuple[str, list[str]] | None = None     # what the line read, for the next turn, as a page is told

    @property
    def ok(self) -> bool:
        return self.status in (DONE, DRY, NOOP)

    @property
    def verified(self) -> bool:
        """Whether the action's effect was positively verified."""
        return self.status == DONE and self.effect is Effect.VERIFIED


def plain_open_detail(opens_in_new_tab: bool, stderr: str) -> tuple[str, str]:
    """The detail and fallback for a generic URL open: a new-tab request is never claimed."""
    claim = "opened" if opens_in_new_tab else "new tab"

    return (stderr.strip() or claim), claim
