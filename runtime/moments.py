from __future__ import annotations

from datetime import date, datetime, time
from typing import Protocol, TypeGuard

SHOWN_FORMAT = "%Y-%m-%d %H:%M"


class NativeDate(Protocol):
    def timeIntervalSince1970(self) -> float: ...

    def dateByAddingTimeInterval_(self, seconds: float) -> object: ...


def is_native_date(held: object) -> TypeGuard[NativeDate]:
    """Whether a control holds a date of the platform."""
    return hasattr(held, "timeIntervalSince1970")


def local_moment(held: NativeDate) -> datetime:
    """The moment a date control holds, in the time zone of this Mac."""
    return datetime.fromtimestamp(held.timeIntervalSince1970())


def shown(held: object) -> str:
    """The date a control holds as the planner reads and writes it, or "" when it holds none."""
    return local_moment(held).strftime(SHOWN_FORMAT) if is_native_date(held) else ""


def read_moment(text: str, held: datetime) -> datetime | None:
    """The moment a text names, taking the day or the hour it leaves out from the one held."""
    day, _, hour = text.strip().replace("T", " ").partition(" ")
    if not day:
        return None
    if ":" in day:
        day, hour = "", text.strip()

    try:
        return datetime.combine(date.fromisoformat(day) if day else held.date(),
                                time.fromisoformat(hour) if hour else held.time())
    except ValueError:
        return None
