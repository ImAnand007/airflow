import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass

GIGABYTE = 1024 ** 3
SMALL_LIMIT = 8 * GIGABYTE
MEDIUM_LIMIT = 18 * GIGABYTE
WINDOWS_PLATFORM = "win32"
NON_WINDOWS_PLATFORM = ""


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


def _read_windows_memory(platform: str, library: Callable[[], object] | None = None) -> int | None:
    """Physical memory through `GlobalMemoryStatusEx`, only where the platform is Windows."""
    if platform != WINDOWS_PLATFORM:
        return None

    from .host.windows import memory

    load_library = library if library is not None else memory.kernel32

    return memory.physical_memory_in_bytes(load_library())


def _memory_platform(module: object | None, platform: str | None) -> str:
    """The platform the Windows reading may use: the injected one, the real one for the real module."""
    if platform is not None:
        return platform

    return sys.platform if module is None else NON_WINDOWS_PLATFORM


def _read_physical_memory(
    module: object | None = None,
    platform: str | None = None,
    library: Callable[[], object] | None = None,
) -> int | None:
    """Physical memory in bytes through the system module, else the Windows reading.

    Args:
        module: The system module with `sysconf`; `os` when not injected.
        platform: A `sys.platform` value; the real one only when no module is injected.
        library: The Windows library loader, so tests can pass a fake.
    """
    current = os if module is None else module
    read_sysconf = getattr(current, "sysconf", None)
    if callable(read_sysconf):
        return _physical_memory_in_bytes(read_sysconf)

    return _read_windows_memory(_memory_platform(module, platform), library)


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
