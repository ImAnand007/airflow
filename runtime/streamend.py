from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from itertools import islice
from threading import Thread
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from .planner import Call

MOST_LINES_AFTER_THE_END = 16


class ReplyLines:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self._lines = response.iter_lines()

    def __iter__(self) -> ReplyLines:
        return self

    def __next__(self) -> str:
        return next(self._lines)


@contextmanager
def opened(exchange: AbstractContextManager[httpx.Response], call: Call) -> Iterator[ReplyLines]:
    """Open a streamed reply and leave its connection ready for the next request once the model ended it.

    A connection is only used again when its response was read to the very end, which comes after the
    model's own last event. That rest is read on a worker: a server that never ends it delays nobody.

    Args:
        exchange: The request to open.
        call: The record of this turn, which says whether the model ended its reply.

    Returns:
        The lines of the reply, and the response they come from.
    """
    lines = ReplyLines(exchange.__enter__())
    try:
        yield lines
    finally:
        if call.is_whole:
            Thread(target=_read_the_rest, args=(exchange, lines), name="planner-stream-end", daemon=True).start()
        else:
            exchange.__exit__(None, None, None)


def _read_the_rest(exchange: AbstractContextManager[httpx.Response], lines: ReplyLines) -> None:
    try:
        with suppress(httpx.HTTPError, httpx.StreamError):     # lost now, the connection is only opened again
            for _ in islice(lines, MOST_LINES_AFTER_THE_END):
                pass
    finally:
        exchange.__exit__(None, None, None)
