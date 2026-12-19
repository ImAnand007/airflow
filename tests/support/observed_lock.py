import threading


class ObservedLock:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._guard = threading.Lock()
        self._entered = 0
        self.contended = threading.Event()

    def __enter__(self) -> "ObservedLock":
        with self._guard:
            self._entered += 1
            if self._entered > 1:
                self.contended.set()
        self._lock.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self._lock.release()
