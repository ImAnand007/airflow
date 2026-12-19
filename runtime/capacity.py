import os
import threading
from collections.abc import Callable
from dataclasses import dataclass

GIGABYTE = 1024 ** 3
SMALL_LIMIT = 8 * GIGABYTE
MEDIUM_LIMIT = 18 * GIGABYTE


@dataclass(frozen=True)
class Settings:
    pointer: bool = False
    second_hearing: bool = False
    whole_sentence_models: bool = False
    concurrent_loads: bool = False


_SMALL = Settings()
_MEDIUM = Settings(pointer=True, second_hearing=True, concurrent_loads=True)
_LARGE = Settings(pointer=True, second_hearing=True, whole_sentence_models=True, concurrent_loads=True)
_lock = threading.Lock()
_current: Settings | None = None


def _physical_memory_in_bytes(read_sysconf: Callable[[str], int]) -> int | None:
    pages = read_sysconf("SC_PHYS_PAGES")
    page_size = read_sysconf("SC_PAGE_SIZE")

    return pages * page_size if pages > 0 and page_size > 0 else None


def _read_physical_memory(module: object = os) -> int | None:
    read_sysconf = getattr(module, "sysconf", None)
    if not callable(read_sysconf):
        return None

    return _physical_memory_in_bytes(read_sysconf)


def _choose(read: Callable[[], object]) -> Settings:
    try:
        size = read()
    except (OSError, ValueError):
        return _SMALL

    if type(size) is not int or size <= SMALL_LIMIT:
        return _SMALL

    return _MEDIUM if size <= MEDIUM_LIMIT else _LARGE


def settings(read: Callable[[], object] | None = None) -> Settings:
    """Choose once per process, or independently for an injected physical byte count."""
    if read is not None:
        return _choose(read)

    global _current
    with _lock:
        if _current is None:
            _current = _choose(_read_physical_memory)

        return _current
