from __future__ import annotations

from collections.abc import Callable
from types import ModuleType
from typing import TYPE_CHECKING

import numpy as np
import pytest

from action.mlx_selector import MLXSelector

if TYPE_CHECKING:
    import mlx.core

    Array = np.ndarray | mlx.core.array


class NumpyBackend:
    array = staticmethod(np.array)
    float32 = np.float32
    argmax = staticmethod(np.argmax)
    take_along_axis = staticmethod(np.take_along_axis)
    logsumexp = staticmethod(np.logaddexp.reduce)

    @staticmethod
    def async_eval(token: np.ndarray, probability: np.ndarray) -> None:
        """NumPy has already evaluated both arrays."""
        assert token.shape == probability.shape


Backend = ModuleType | type[NumpyBackend]


@pytest.fixture(scope="module", params=["numpy", "mlx"])
def backend(request: pytest.FixtureRequest) -> Backend:
    """Always exercise decoding with a fake and repeat with MLX when available."""
    if request.param == "numpy":
        return NumpyBackend

    try:
        import mlx.core as mx

        mx.eval(mx.array([0]))
    except ModuleNotFoundError as error:
        if error.name not in {"mlx", "mlx.core"}:
            raise

        pytest.skip("MLX is not installed")
    except (RuntimeError, ImportError) as error:
        if not _is_missing_metal(str(error)):
            raise

        pytest.skip(str(error))

    return mx


def _is_missing_metal(message: str) -> bool:
    return any(reason in message.lower() for reason in (
        "no metal device", "metal is not available", "metal backend is not available",
        "[metal::device] unable to get default device", "[metal::device] unable to get the default device",
        "[metal::device] no gpu", "[metal::device] no devices found",
    ))


def test_unrelated_mlx_errors_are_not_backend_skips() -> None:
    """A Metal kernel failure must still fail the test."""
    assert _is_missing_metal("No Metal device found")
    assert _is_missing_metal("[metal::device] No devices found.")
    assert not _is_missing_metal("[metal::device] kernel compilation failed")


def _selector(backend: Backend, eos: set[int], max_tokens: int) -> MLXSelector:
    sel = MLXSelector.__new__(MLXSelector)
    sel.mx = backend
    sel.eos = eos
    sel.max_tokens = max_tokens
    return sel


def _scripted_step(backend: Backend, rows: list[list[float]]) -> Callable[[Array], Array]:
    remaining = iter(rows)

    def step(token_ids: Array) -> Array:
        return backend.array([next(remaining)], dtype=backend.float32)

    return step


def _softmax(logits: list[float]) -> np.ndarray:
    z = np.asarray(logits, dtype=np.float64)
    e = np.exp(z - z.max())
    return e / e.sum()


def _row(peak: int, size: int = 5) -> list[float]:
    row = [-1.0] * size
    row[peak] = 1.0
    return row


def test_the_loop_stops_at_an_end_token(backend: Backend) -> None:
    """Exclude the end token and everything after it."""
    sel = _selector(backend, eos={3}, max_tokens=10)
    step = _scripted_step(backend, [_row(0), _row(2), _row(3), _row(1)])

    tokens = [token for token, _ in sel._decode_tokens(step, backend.array([[0]]))]

    assert tokens == [0, 2]


def test_the_loop_stops_at_max_tokens(backend: Backend) -> None:
    """Respect the limit without an end token."""
    sel = _selector(backend, eos={9}, max_tokens=2)
    step = _scripted_step(backend, [_row(0), _row(1), _row(2), _row(3)])

    tokens = [token for token, _ in sel._decode_tokens(step, backend.array([[0]]))]

    assert tokens == [0, 1]


def test_the_chosen_tokens_are_the_argmax_of_the_logits(backend: Backend) -> None:
    """Select the highest logit, including ties."""
    sel = _selector(backend, eos={9}, max_tokens=4)
    rows = [[0.1, 0.7, 0.2], [0.5, 0.1, 0.4], [0.0, 0.0, 0.9], [0.3, 0.3, 0.3], [0.1, 0.1, 0.1]]
    step = _scripted_step(backend, rows)

    tokens = [token for token, _ in sel._decode_tokens(step, backend.array([[0]]))]

    assert tokens == [int(np.argmax(row)) for row in rows[:4]]


def test_each_probability_is_the_chosen_logit_minus_logsumexp(backend: Backend) -> None:
    """Compare each chosen probability to the full softmax."""
    sel = _selector(backend, eos={9}, max_tokens=4)
    rows = [[0.1, 0.7, 0.2], [0.5, 0.1, 0.4], [0.0, 0.0, 0.9], [0.3, 0.3, 0.3], [0.1, 0.1, 0.1]]
    step = _scripted_step(backend, rows)

    probs = [prob for _, prob in sel._decode_tokens(step, backend.array([[0]]))]

    expected = [_softmax(row)[int(np.argmax(row))] for row in rows[:4]]
    assert probs == pytest.approx(expected, rel=1e-5, abs=1e-6)


def test_the_minimum_probability_is_the_smallest_of_the_tokens(backend: Backend) -> None:
    """Preserve the confidence of the least certain token."""
    sel = _selector(backend, eos={9}, max_tokens=3)
    rows = [[0.0, 2.0], [0.0, 0.5], [2.0, 0.0], [0.1, 0.1]]
    step = _scripted_step(backend, rows)

    probs = [prob for _, prob in sel._decode_tokens(step, backend.array([[0]]))]

    assert min(probs) == pytest.approx(min(_softmax(row)[int(np.argmax(row))] for row in rows[:3]),
                                       rel=1e-5, abs=1e-6)
