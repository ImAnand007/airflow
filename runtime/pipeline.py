from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

Prepared = TypeVar("Prepared")
Verified = TypeVar("Verified")


def overlap(prepare: Callable[[], Prepared], verify: Callable[[], Verified]) -> tuple[Prepared, Verified]:
    """Run local preparation on a worker while verification runs on this thread.

    Args:
        prepare: Local preparation over one immutable frame.
        verify: Verification of the same frame, run on the calling thread.

    Returns:
        The prepared value and the verification result, after both finish.
    """
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="picture-prepare") as workers:
        pending = workers.submit(prepare)
        checked = verify()
        prepared = pending.result()

    return prepared, checked
