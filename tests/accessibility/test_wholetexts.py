from __future__ import annotations

import tests.support.axfakes as F
from runtime import axtree
from runtime.ax_labels import LABEL_CHARACTER_LIMIT, MAX_LABELS
from runtime.snapshot import Snapshot

FRAME = [0, 0, 400, 300]
LONG = f"{'a long message about many other things ' * 3}and the parcel was delivered"


def _read(texts: list[str]) -> Snapshot:
    names = [f"text {number}" for number in range(len(texts))]
    nodes = {"app": {"AXFocusedWindow": "window", "AXMenuBar": None},
             "window": {"AXRole": "AXWindow", "AXTitle": "Orders", "AXFrame": FRAME, "AXChildren": names},
             **{name: {"AXRole": "AXStaticText", "AXValue": text, "AXFrame": [0, 0, 100, 20]}
                for name, text in zip(names, texts, strict=True)}}

    return axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=False)


def test_a_read_keeps_the_end_of_a_text_that_is_cut_for_the_planner() -> None:
    snapshot = _read([LONG])

    assert snapshot.whole_texts == (LONG,) and snapshot.texts == [LONG[:LABEL_CHARACTER_LIMIT]]


def test_a_read_keeps_the_texts_past_the_last_one_that_a_planner_is_shown() -> None:
    said = [f"Order {number}" for number in range(MAX_LABELS + 5)]
    snapshot = _read(said)

    assert list(snapshot.whole_texts) == said and snapshot.texts == said[:MAX_LABELS]
