from typing import Protocol


class MemoryStatusFunction(Protocol):
    argtypes: list[object]
    restype: object

    def __call__(self, status: object) -> int: ...


class Kernel32Library(Protocol):
    GlobalMemoryStatusEx: MemoryStatusFunction


def kernel32() -> Kernel32Library:
    """The Windows kernel32 library, loaded the first time it is asked for."""
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def _memory_status_type() -> type:
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_uint32),
            ("memory_load", ctypes.c_uint32),
            ("total_physical", ctypes.c_uint64),
            ("available_physical", ctypes.c_uint64),
            ("total_page_file", ctypes.c_uint64),
            ("available_page_file", ctypes.c_uint64),
            ("total_virtual", ctypes.c_uint64),
            ("available_virtual", ctypes.c_uint64),
            ("available_extended_virtual", ctypes.c_uint64),
        ]

    return MemoryStatus


def physical_memory_in_bytes(library: Kernel32Library) -> int | None:
    """Total physical memory in bytes through `GlobalMemoryStatusEx`, or None when it fails."""
    import ctypes

    status = _memory_status_type()()
    status.length = ctypes.sizeof(type(status))
    read = library.GlobalMemoryStatusEx
    read.argtypes = [ctypes.POINTER(type(status))]
    read.restype = ctypes.c_int
    if not read(status):
        return None

    return int(status.total_physical) or None
