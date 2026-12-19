from __future__ import annotations

import gc
import threading
import weakref
from collections.abc import Callable

from runtime.axtree import Snapshot
from runtime.voice_preparation import VoicePreparation


def test_idle_worker_releases_the_last_callback_and_snapshot() -> None:
    preparations: list[VoicePreparation] = []
    holding_condition = threading.Event()

    def run(prime: Callable[[Snapshot], object], snapshot: Snapshot, generation: int, clear_epoch: int) -> None:
        preparations[0]._condition.acquire()
        holding_condition.set()

    preparation = VoicePreparation(run)
    preparations.append(preparation)
    snapshot = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": 1})
    snapshot_reference = weakref.ref(snapshot)

    def prime(_: Snapshot) -> None:
        return None

    prime_reference = weakref.ref(prime)
    try:
        preparation.schedule(prime, snapshot, 1)
        del prime
        del snapshot

        assert holding_condition.wait(2)
        with preparation._condition:
            assert preparation._worker is not None and preparation._worker.is_alive()
            gc.collect()
            assert prime_reference() is None
            assert snapshot_reference() is None
    finally:
        preparation.close()
        if preparation._worker is not None:
            preparation._worker.join(2)
