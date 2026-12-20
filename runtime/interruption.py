from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator


def guarded_lines(lines: Iterable[str], check_current: Callable[[], None]) -> Iterator[str]:
    """Yield each line while the request is current, closing the source iterator when this generator ends."""
    iterator = iter(lines)
    try:
        while True:
            check_current()
            try:
                line = next(iterator)
            except StopIteration:
                return

            check_current()
            yield line
    finally:
        close = getattr(iterator, "close", None)
        if callable(close):
            close()
