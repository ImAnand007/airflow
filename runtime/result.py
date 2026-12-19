from dataclasses import dataclass

DONE, FAILED, STALE, REFUSED, STOPPED, DRY, NOOP = "done", "failed", "stale", "refused", "stopped", "dry_run", "noop"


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

    @property
    def ok(self) -> bool:
        return self.status in (DONE, DRY, NOOP)
