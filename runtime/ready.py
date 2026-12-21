from __future__ import annotations

import hashlib
import time

from .notifications import NOTIFICATIONS as NOTIFICATIONS, Observer as Observer


def fingerprint(snapshot) -> tuple:
    """A hashable summary that is equal for two reads of a screen that means the same."""
    app = snapshot.app or {}
    elements = snapshot.elements
    pairs = tuple((e.kind, e.label) for e in elements[:60])

    return (
        app.get("bundle_id", ""),
        snapshot.window,
        len(elements),
        sum(1 for e in elements if e.in_web),
        hashlib.blake2b(repr(pairs).encode("utf-8"), digest_size=8).hexdigest(),
    )


def wait_stable(sample, timeout_s=4.0, interval_s=0.12, need=2, accept=None,
                clock=time.monotonic, sleep=time.sleep, wake=None, stopped=None) -> dict:
    """Read until `need` reads in a row agree, or time runs out."""
    start = clock()
    deadline = start + max(0.0, timeout_s)
    waiter = wake or sleep
    last = None
    prev = None
    streak = 0
    samples = 0
    while True:
        if stopped is not None and stopped():
            break
        if samples and clock() >= deadline:
            break
        read_at = clock()
        last = sample()
        samples += 1
        fp = fingerprint(last)
        streak = streak + 1 if fp == prev else 1
        prev = fp
        if streak >= need and (accept is None or accept(last)):
            return {"stable": True, "ms": round((clock() - start) * 1000.0, 1),
                    "samples": samples, "last": last}
        now = clock()
        if now >= deadline:
            break
        delay = min(max(0.0, read_at + interval_s - now), deadline - now)
        if delay > 0:
            waiter(delay)
    return {"stable": False, "ms": round((clock() - start) * 1000.0, 1),
            "samples": samples, "last": last}


def has_content(snapshot, min_web: int) -> bool:
    """Whether a read of a page has something to act on."""
    return bool(snapshot.scope) or sum(1 for e in snapshot.elements if e.in_web) >= min_web


def wait_page(reader, capture, timeout_s=6.0, min_web=1, **kw) -> dict:
    """Wait until the page in front has content and has stopped filling in."""
    def sample():
        return capture(reader)

    def accept(snapshot):
        return has_content(snapshot, min_web)

    out = wait_stable(sample, timeout_s=timeout_s, accept=accept, **kw)
    out["snapshot"] = out["last"]
    return out


def wait_change(reader, capture, before, timeout_s=2.5, **kw) -> dict:
    """Wait until the screen has changed from `before` and settled again."""
    def sample():
        return capture(reader)

    out = wait_stable(sample, timeout_s=timeout_s,
                      accept=lambda snapshot: fingerprint(snapshot) != before, **kw)
    out["changed"] = out["stable"]
    return out
