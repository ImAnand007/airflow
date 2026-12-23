from __future__ import annotations

from math import isfinite

from runtime.steering.track import Track


def test_what_was_measured_as_still_gets_to_a_place_very_late_and_not_never() -> None:
    track = Track((100.0, 100.0), (1, 0), 10.0, speed=0.0, at=5.0)

    arrives_at = track.moment_at((160.0, 100.0))

    assert isfinite(arrives_at) and arrives_at > 30.0
