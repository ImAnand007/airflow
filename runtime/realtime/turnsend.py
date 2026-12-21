from collections.abc import Callable

from .outbox import Kind

Sender = Callable[[Callable[[], None]], None]


def turn_sender(backend: object, entries: list[tuple[Kind, Sender]], can_continue: Callable[[], bool]) -> Sender:
    """Group surviving items into one provider turn on the outbound thread."""
    begin = getattr(backend, "begin_turn", None)
    flush = getattr(backend, "flush_turn", None)

    def send_turn(ensure_unused: Callable[[], None]) -> None:
        started = False

        def ensure_started() -> None:
            nonlocal started
            if started:
                return
            if callable(begin):
                begin()
            started = True

        for _, entry in entries:
            if not can_continue():
                return
            entry(ensure_started)
        if started and callable(flush) and can_continue():
            flush()

    return send_turn
