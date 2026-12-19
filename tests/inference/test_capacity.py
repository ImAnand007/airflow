import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from runtime import capacity


def test_importing_capacity_leaves_the_probe_and_inference_runtimes_idle() -> None:
    check = """
import sys
from runtime import capacity
assert capacity._current is None
assert not {"mlx", "torch", "transformers", "mlx_whisper"}.intersection(sys.modules)
"""
    subprocess.run([sys.executable, "-c", check], cwd=Path(__file__).resolve().parents[2], check=True)


@pytest.mark.parametrize("size", [None, 0, -1, True, "false", 8 * capacity.GIGABYTE])
def test_small_or_invalid_sizes_keep_only_the_core_models(size: object) -> None:
    settings = capacity.settings(lambda: size)

    assert not settings.pointer
    assert not settings.second_hearing
    assert not settings.whole_sentence_models
    assert not settings.concurrent_loads


def test_a_failed_memory_probe_uses_the_small_policy() -> None:
    def unavailable() -> int:
        raise OSError("unavailable")

    assert capacity.settings(unavailable) == capacity.settings(lambda: 8 * capacity.GIGABYTE)


@pytest.mark.parametrize("gigabytes", [16, 18])
def test_simultaneous_requests_cannot_admit_both_models_on_medium_macs(gigabytes: int) -> None:
    def request(model: str) -> bool:
        settings = capacity.settings(lambda: gigabytes * capacity.GIGABYTE)

        return settings.pointer if model == "pointer" else settings.whole_sentence_models

    with ThreadPoolExecutor(max_workers=2) as workers:
        decisions = list(workers.map(request, ["pointer", "whisper"] * 4))

    assert decisions == [True, False] * 4


def test_medium_macs_keep_per_language_hearing_available() -> None:
    settings = capacity.settings(lambda: 16 * capacity.GIGABYTE)

    assert settings.second_hearing


def test_large_macs_allow_both_optional_models() -> None:
    settings = capacity.settings(lambda: 24 * capacity.GIGABYTE)

    assert settings.pointer and settings.whole_sentence_models
    assert settings.second_hearing and settings.concurrent_loads
