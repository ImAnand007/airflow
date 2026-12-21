from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from runtime import capacity


@contextmanager
def capacity_policy(gigabytes: int) -> Iterator[None]:
    """Apply the memory policy of a machine with this much memory, whatever the tests run on."""
    previous = capacity._current
    capacity._current = capacity.settings(lambda: gigabytes * capacity.GIGABYTE)
    try:
        yield
    finally:
        capacity._current = previous
