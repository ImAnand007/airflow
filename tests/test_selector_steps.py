from __future__ import annotations

from collections.abc import Callable

import numpy as np

from action.mlx_selector import MLXSelector


class RecordingBackend:
    float32 = np.float32
    argmax = staticmethod(np.argmax)
    take_along_axis = staticmethod(np.take_along_axis)
    logsumexp = staticmethod(np.logaddexp.reduce)

    def __init__(self) -> None:
        self.array_calls = 0

    def array(self, values: object, dtype: object = None) -> np.ndarray:
        self.array_calls += 1
        return np.array(values, dtype=dtype)

    def async_eval(self, token: np.ndarray, probability: np.ndarray) -> None:
        """NumPy evaluates arrays eagerly."""
        assert token.shape == (1,)
        assert probability.shape == (1,)


def _selector(backend: RecordingBackend, eos: set[int], max_tokens: int) -> MLXSelector:
    sel = MLXSelector.__new__(MLXSelector)
    sel.mx = backend
    sel.eos = eos
    sel.max_tokens = max_tokens
    return sel


def _recording_step(backend: RecordingBackend, rows: list[list[float]]
                    ) -> tuple[Callable[[np.ndarray], np.ndarray], list[np.ndarray]]:
    remaining = iter(rows)
    inputs: list[np.ndarray] = []

    def step(token_ids: np.ndarray) -> np.ndarray:
        inputs.append(np.array(token_ids))
        return np.array([next(remaining)], dtype=backend.float32)

    return step, inputs


def _row(peak: int, size: int = 10) -> list[float]:
    row = [-1.0] * size
    row[peak] = 1.0
    return row


def test_each_step_receives_the_previous_token_without_a_new_array() -> None:
    backend = RecordingBackend()
    sel = _selector(backend, eos={9}, max_tokens=3)
    step, inputs = _recording_step(backend, [_row(2), _row(1), _row(4), _row(9)])
    first_input = backend.array([[0]])
    backend.array_calls = 0

    tokens = [token for token, _ in sel._decode_tokens(step, first_input)]

    assert tokens == [2, 1, 4]
    assert backend.array_calls == 0
    assert [array.tolist() for array in inputs] == [[[0]], [[2]], [[1]], [[4]]]
    assert all(array.shape == (1, 1) for array in inputs)


def test_the_end_token_stops_the_loop_before_another_step() -> None:
    backend = RecordingBackend()
    sel = _selector(backend, eos={3}, max_tokens=10)
    step, inputs = _recording_step(backend, [_row(0), _row(2), _row(3), _row(1)])
    first_input = backend.array([[0]])
    backend.array_calls = 0

    tokens = [token for token, _ in sel._decode_tokens(step, first_input)]

    assert tokens == [0, 2]
    assert backend.array_calls == 0
    assert [array.tolist() for array in inputs] == [[[0]], [[0]], [[2]]]
