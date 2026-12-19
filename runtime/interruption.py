from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator


def guarded_lines(lines: Iterable[str], check_current: Callable[[], None]) -> Iterator[str]:
    """Yield each line while the request is current, checking before reading and forwarding it."""
    iterator = iter(lines)
    while True:
        check_current()
        try:
            line = next(iterator)
        except StopIteration:
            return

        check_current()
        yield line
