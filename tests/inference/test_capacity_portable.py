from types import SimpleNamespace

import pytest

from runtime import capacity


class FakeSystem:
    def __init__(self, pages: int, page_size: int) -> None:
        self.pages = pages
        self.page_size = page_size

    def sysconf(self, name: str) -> int:
        if name == "SC_PHYS_PAGES":
            return self.pages

        return self.page_size


class RaisingSystem:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def sysconf(self, name: str) -> int:
        raise self.error


class MissingSysconfSystem:
    pass


def memory_settings(module: object) -> capacity.Settings:
    return capacity.settings(lambda: capacity._read_physical_memory(module))


def test_missing_sysconf_falls_back_to_small_settings() -> None:
    for module in (MissingSysconfSystem(), SimpleNamespace(sysconf=None)):
        assert memory_settings(module) == capacity.Settings()


def test_fake_sysconf_reads_physical_memory_in_bytes() -> None:
    pages = 4_194_304
    page_size = 4096
    system = FakeSystem(pages, page_size)

    assert capacity._read_physical_memory(system) == pages * page_size


@pytest.mark.parametrize(("pages", "page_size"), [(0, 4096), (100, 0), (-1, 4096), (100, -1)])
def test_nonpositive_sysconf_values_are_unavailable(pages: int, page_size: int) -> None:
    system = FakeSystem(pages, page_size)

    assert capacity._read_physical_memory(system) is None
    assert memory_settings(system) == capacity.Settings()


@pytest.mark.parametrize(
    ("physical_memory", "expected"),
    [
        (capacity.SMALL_LIMIT, capacity._SMALL),
        (capacity.SMALL_LIMIT + 1, capacity._MEDIUM),
        (capacity.MEDIUM_LIMIT, capacity._MEDIUM),
        (capacity.MEDIUM_LIMIT + 1, capacity._LARGE),
    ],
)
def test_settings_tiers_at_memory_boundaries(physical_memory: int, expected: capacity.Settings) -> None:
    assert capacity.settings(lambda: physical_memory) == expected


@pytest.mark.parametrize("physical_memory", [None, True, "large", -1])
def test_malformed_physical_memory_is_small(physical_memory: object) -> None:
    assert capacity.settings(lambda: physical_memory) == capacity._SMALL


@pytest.mark.parametrize("error", [OSError("unsupported"), ValueError("unknown name")])
def test_sysconf_lookup_errors_fall_back_to_small_settings(error: Exception) -> None:
    assert memory_settings(RaisingSystem(error)) == capacity._SMALL


def test_unrelated_sysconf_errors_are_not_hidden() -> None:
    with pytest.raises(TypeError):
        memory_settings(RaisingSystem(TypeError("bad sysconf call")))
