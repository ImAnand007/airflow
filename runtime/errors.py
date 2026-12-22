from __future__ import annotations


class BrainError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, *, is_uncharged: bool = False) -> None:
        """Keep the status, and whether the service never took the request, so it cannot have charged for it."""
        super().__init__(message)
        self.status_code = status_code
        self.is_uncharged = is_uncharged

    @property
    def is_passing(self) -> bool:
        """Whether the same request may well be answered if it is sent again."""
        return self.status_code is not None and self.status_code >= 500


class Unanswered(BrainError):
    @property
    def is_passing(self) -> bool:
        """The connection failed or went silent, which says nothing about the request."""
        return True


class Interrupted(BrainError):
    pass
