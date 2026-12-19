from __future__ import annotations

import threading

from runtime.safety import StopFlag


def test_new_flag_has_revision_zero_and_is_clear() -> None:
    flag = StopFlag()

    assert flag.revision() == 0
    assert not flag.is_set()


def test_every_set_advances_revision_even_when_already_set() -> None:
    flag = StopFlag()

    flag.set()
    flag.set()
    flag.set()

    assert flag.revision() == 3
    assert flag.is_set()


def test_clear_keeps_revision_and_resets_pending_stop() -> None:
    flag = StopFlag()
    flag.set()
    flag.set()

    flag.clear()

    assert flag.revision() == 2
    assert not flag.is_set()


def test_set_after_clear_keeps_advancing_revision() -> None:
    flag = StopFlag()
    flag.set()
    flag.clear()

    flag.set()

    assert flag.revision() == 2
    assert flag.is_set()


def test_clear_if_current_clears_on_matching_revision() -> None:
    flag = StopFlag()
    flag.set()
    current = flag.revision()

    cleared = flag.clear_if_current(current)

    assert cleared
    assert flag.revision() == current
    assert not flag.is_set()


def test_clear_if_current_rejects_stale_revision_after_repeated_stop() -> None:
    flag = StopFlag()
    stale = flag.revision()
    flag.set()
    flag.set()

    cleared = flag.clear_if_current(stale)

    assert not cleared
    assert flag.is_set()
    assert flag.revision() == 2


def test_clear_if_current_rejects_handle_from_previous_cleared_stop() -> None:
    flag = StopFlag()
    flag.set()
    previous = flag.revision()
    assert flag.clear_if_current(previous)
    flag.set()

    cleared = flag.clear_if_current(previous)

    assert not cleared
    assert flag.is_set()
    assert flag.revision() == 2


def test_clear_if_current_for_superseded_generation_leaves_flag_set() -> None:
    flag = StopFlag()
    flag.set()
    first = flag.revision()
    flag.set()
    second = flag.revision()

    assert not flag.clear_if_current(first)
    assert flag.is_set()
    assert flag.clear_if_current(second)
    assert not flag.is_set()
    assert flag.revision() == second


def test_concurrent_sets_advance_revision_without_lost_updates() -> None:
    flag = StopFlag()
    thread_count = 8
    sets_per_thread = 250
    barrier = threading.Barrier(thread_count)

    def set_repeatedly() -> None:
        barrier.wait()
        for _ in range(sets_per_thread):
            flag.set()

    threads = [threading.Thread(target=set_repeatedly) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert flag.revision() == thread_count * sets_per_thread
    assert flag.is_set()


def test_interleaved_stop_and_stale_clear_never_leave_new_stop_cleared() -> None:
    for _ in range(50):
        flag = StopFlag()
        barrier = threading.Barrier(2)

        def stop() -> None:
            barrier.wait()
            flag.set()

        def clear_initial() -> None:
            barrier.wait()
            flag.clear_if_current(0)

        threads = [threading.Thread(target=stop), threading.Thread(target=clear_initial)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert flag.revision() == 1
        assert flag.is_set()


def test_interleaved_repeated_stops_and_initial_clear_keep_latest_stop() -> None:
    flag = StopFlag()
    barrier = threading.Barrier(2)
    stops = 500

    def stop_repeatedly() -> None:
        barrier.wait()
        for _ in range(stops):
            flag.set()

    thread = threading.Thread(target=stop_repeatedly)
    thread.start()
    barrier.wait()
    flag.clear_if_current(0)
    thread.join()

    assert flag.revision() == stops
    assert flag.is_set()
