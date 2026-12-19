from __future__ import annotations

import threading
from types import SimpleNamespace

from action.mlx_selector import MLXSelector
from runtime.planner import Call


class FakeMX:
    def __init__(self) -> None:
        self.cache_clears = 0

    def clear_cache(self) -> None:
        self.cache_clears += 1


class FakePrefilter:
    def __init__(self) -> None:
        self.net = object()
        self.cache: dict[str, object] = {}
        self.labeled: list[str] = []

    def labels(self, texts: list[str]) -> list[object]:
        self.labeled.extend(texts)
        return []


def _selector() -> MLXSelector:
    selector = MLXSelector.__new__(MLXSelector)
    selector.model = "test-selector"
    selector.net = object()
    selector._static_state = ["static"]
    selector.mx = FakeMX()
    selector._lock = threading.RLock()
    selector.pre = FakePrefilter()
    selector.last = Call(provider="mlx", model="test-selector", text="private reply")
    selector.last.candidates = [1, 2]
    return selector


def test_release_clears_the_last_call_and_the_prefilter_cache() -> None:
    selector = _selector()
    previous = selector.last
    selector.pre.cache["button private label"] = object()

    released = selector.release()

    assert released is True
    assert selector.net is None
    assert selector.last is not previous
    assert selector.last.text == ""
    assert selector.last.provider == "mlx"
    assert selector.last.model == "test-selector"
    assert selector.pre.cache == {}


def test_release_clears_transient_state_even_when_the_model_is_unloaded() -> None:
    selector = _selector()
    selector.net = None
    previous = selector.last
    selector.pre.cache["button private label"] = object()

    released = selector.release()

    assert released is False
    assert selector.last is not previous
    assert selector.last.text == ""
    assert selector.pre.cache == {}
    assert selector.mx.cache_clears == 0


def test_clear_history_clears_transient_state_without_unloading_the_model() -> None:
    selector = _selector()
    net = selector.net
    static_state = selector._static_state
    prefilter_net = selector.pre.net
    selector.pre.cache["button private label"] = object()

    cleared = selector.clear_history()

    assert cleared is None
    assert selector.net is net
    assert selector._static_state is static_state
    assert selector.pre.net is prefilter_net
    assert selector.mx.cache_clears == 0
    assert selector.last.text == ""
    assert selector.pre.cache == {}


def test_prime_waits_for_the_selector_lock_before_embedding_labels() -> None:
    selector = _selector()
    snapshot = SimpleNamespace(elements=[SimpleNamespace(kind="button", label="Save")])
    started = threading.Event()
    finished = threading.Event()

    def run_prime() -> None:
        started.set()
        selector.prime(snapshot)
        finished.set()

    with selector._lock:
        thread = threading.Thread(target=run_prime)
        thread.start()
        assert started.wait(2)
        assert not finished.wait(0.1)

    thread.join(2)

    assert finished.is_set()
    assert selector.pre.labeled == ["button Save"]


def test_release_waits_for_the_selector_lock_before_dropping_the_model() -> None:
    selector = _selector()
    started = threading.Event()
    finished = threading.Event()

    def run_release() -> None:
        started.set()
        selector.release()
        finished.set()

    with selector._lock:
        thread = threading.Thread(target=run_release)
        thread.start()
        assert started.wait(2)
        assert not finished.wait(0.1)

    thread.join(2)

    assert finished.is_set()
    assert selector.net is None
