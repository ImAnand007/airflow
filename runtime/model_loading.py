from __future__ import annotations

import threading
from typing import Callable


def _load_in_parallel(loaders: list[tuple[str, Callable[[], object]]]) -> dict[str, object]:
    """Run every loader at the same time and return what each one produced, by name.

    Each loader runs on its own thread and every thread is joined before this returns, so a loader
    that fails never leaves another one running. The first failure is raised once all have ended.

    Args:
        loaders: The name and callable of each model to load.

    Returns:
        Each loader's result, keyed by its name.

    Raises:
        BaseException: The first error a loader raised, after every loader has ended.
    """
    results: dict[str, object] = {}
    errors: dict[str, BaseException] = {}

    def run(name: str, loader: Callable[[], object]) -> None:
        try:
            results[name] = loader()
        except BaseException as error:  # noqa: BLE001  kept here, raised once every thread has ended
            errors[name] = error

    threads = [threading.Thread(target=run, args=(name, loader), name=f"freefall-load-{name}", daemon=True)
               for name, loader in loaders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for name, _loader in loaders:
        if name in errors:
            raise errors[name]

    return results


def _load_models_together(loaders: list[tuple[str, Callable[[], object]]],
                          concurrent: bool | None = None) -> dict[str, object]:
    """Load every model at the same time, or one after another when this Mac cannot hold them all
    at once (runtime/capacity.py, runtime/mem.py).

    Args:
        loaders: The name and callable of each model to load.
        concurrent: Whether to load them together; None asks runtime/mem.py.

    Returns:
        Each loader's result, keyed by its name.
    """
    if concurrent is None:
        from . import mem
        concurrent = mem.concurrent_loads_allowed()
    if concurrent:
        return _load_in_parallel(loaders)
    return {name: loader() for name, loader in loaders}
