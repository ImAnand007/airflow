import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from runtime import capacity
from runtime.host.windows import memory

MEMORY_STATUS_SIZE = 64


def kernel32_reporting(total_physical: int, succeeds: bool = True) -> SimpleNamespace:
    def global_memory_status_ex(status: object) -> int:
        status.total_physical = total_physical
        return int(succeeds)

    return SimpleNamespace(GlobalMemoryStatusEx=global_memory_status_ex)


def test_global_memory_status_ex_supplies_the_total_physical_memory() -> None:
    total = 17 * capacity.GIGABYTE

    assert memory.physical_memory_in_bytes(kernel32_reporting(total)) == total


def test_a_failed_global_memory_status_ex_read_reports_nothing() -> None:
    assert memory.physical_memory_in_bytes(kernel32_reporting(0, succeeds=False)) is None


def test_a_zero_total_is_treated_as_unreadable() -> None:
    assert memory.physical_memory_in_bytes(kernel32_reporting(0)) is None


def test_the_status_buffer_declares_the_size_the_api_expects() -> None:
    declared = []
    kernel32 = kernel32_reporting(1)
    read = kernel32.GlobalMemoryStatusEx

    def capture(status: object) -> int:
        declared.append(status.length)
        return read(status)

    kernel32.GlobalMemoryStatusEx = capture

    memory.physical_memory_in_bytes(kernel32)

    assert declared == [MEMORY_STATUS_SIZE]


def test_a_windows_reading_chooses_the_settings_tier() -> None:
    read = lambda: capacity._read_windows_memory("win32", lambda: kernel32_reporting(24 * capacity.GIGABYTE))

    assert capacity.settings(read) == capacity._LARGE


def test_a_platform_that_is_not_windows_never_loads_the_library() -> None:
    def unexpected_load() -> object:
        raise AssertionError("the Windows library was loaded off Windows")

    assert capacity._read_windows_memory("linux", unexpected_load) is None
    assert capacity._read_windows_memory("darwin", unexpected_load) is None


def test_a_windows_platform_without_sysconf_reads_the_windows_physical_memory() -> None:
    library = lambda: kernel32_reporting(24 * capacity.GIGABYTE)

    total = capacity._read_physical_memory(SimpleNamespace(), platform="win32", library=library)

    assert total == 24 * capacity.GIGABYTE


def test_a_windows_platform_without_sysconf_chooses_the_settings_tier() -> None:
    library = lambda: kernel32_reporting(8 * capacity.GIGABYTE)
    read = lambda: capacity._read_physical_memory(SimpleNamespace(), platform="win32", library=library)

    assert capacity.settings(read) == capacity._SMALL


def test_another_platform_without_sysconf_reads_nothing() -> None:
    assert capacity._read_physical_memory(SimpleNamespace(), platform="darwin") is None


def test_an_injected_module_without_sysconf_never_touches_windows() -> None:
    def unexpected_load() -> object:
        raise AssertionError("the Windows library was loaded for an injected module")

    assert capacity._read_physical_memory(SimpleNamespace(), library=unexpected_load) is None


def test_an_injected_module_uses_a_non_windows_platform() -> None:
    assert capacity._memory_platform(SimpleNamespace(), None) != capacity.WINDOWS_PLATFORM


def test_importing_capacity_does_not_load_the_windows_memory_module() -> None:
    check = """
import sys
from runtime import capacity
assert "runtime.host.windows.memory" not in sys.modules
"""
    subprocess.run([sys.executable, "-c", check], cwd=Path(__file__).resolve().parents[2], check=True)
