from __future__ import annotations

from datetime import datetime


class NativeDate:
    """A date as the Mac hands it over: no Python type, only the two methods asked of it."""

    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def timeIntervalSince1970(self) -> float:
        return self.moment.timestamp()

    def dateByAddingTimeInterval_(self, seconds: float) -> NativeDate:
        return NativeDate(datetime.fromtimestamp(self.moment.timestamp() + seconds))
