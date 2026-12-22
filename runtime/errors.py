from __future__ import annotations

ACCOUNT_REFUSED_STATUS = 401
NO_CREDIT_STATUS = 402
RATE_LIMIT_STATUS = 429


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


class Unreadable(Unanswered):
    pass


class Throttled(BrainError):
    @property
    def is_passing(self) -> bool:
        """An API takes the request again in a moment; a subscription at its limit does not, and never raises this."""
        return True


def api_error(message: str, status_code: int | None, *, is_uncharged: bool = False) -> BrainError:
    """The error for a request an API failed, by the status it gave."""
    kind = Throttled if status_code == RATE_LIMIT_STATUS else BrainError

    return kind(message, status_code, is_uncharged=is_uncharged)


class OverBudget(BrainError):
    pass


class Interrupted(BrainError):
    pass
