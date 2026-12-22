from __future__ import annotations

from runtime.sightings import Sightings
from runtime.snapshot import Snapshot

APP = {"name": "Board", "pid": 3}


def test_only_words_that_come_or_go_are_news_and_only_once() -> None:
    sightings = Sightings(lambda: 0.0)
    sightings.begin()
    for texts, is_news in ((["12:00:01", "Pending"], False), (["12:00:02", "Pending"], False),
                           (["12:00:03", "Pending", "Ana declined"], True), (["12:00:04", "Pending", "Ana declined"], False)):
        sightings.see("turn", Snapshot(app=APP, window="Board", texts=texts))

        assert sightings.take_news() is is_news
