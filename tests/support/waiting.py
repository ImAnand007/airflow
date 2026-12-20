import time
from collections.abc import Callable


def wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> bool:
    """Poll a predicate up to the deadline, checking once more at timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True

        time.sleep(0.005)

    return predicate()
