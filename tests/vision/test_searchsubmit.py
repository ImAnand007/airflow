from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.binding import Binding
from runtime.result import Result
from runtime.screencache import ScreenCache
from runtime.session_types import Report
from runtime.snapshot import Element, Snapshot
from tests.support.revisions import Streams
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, pixels_for
from tests.vision.test_visual_dispatch import LocalSession

TYPE = 'type #1 "mechanical keyboard"'
ENTER = "key enter"


class SearchReader(PictureReader):
    long_page = False

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        info, stats = super().window(pid, limits)
        nodes = info["tree"]["children"][0]["children"]
        for node, field in zip(nodes, self.snapshot.elements, strict=True):
            node.update(focused=field.focused, selected=field.selected, value=field.value)
        if self.long_page and limits.max_nodes > 600:
            nodes.append({"role": "AXButton", "title": "Footer", "_ax": "footer", "in_web": True})
        return info, stats


class Search:
    def __init__(self, role: str = "AXComboBox", kind: str = "combobox") -> None:
        self.field = Element(1, role, kind, "Search", in_web=True, handle="search",
                             frame=[50, 100, 400, 42], focused=True)
        self.other = replace(self.field, id=2, handle="other", focused=False, frame=[50, 250, 400, 42])
        self.page = Snapshot(app={"name": "Chrome", "pid": 3, "bundle_id": "com.google.Chrome"},
                             window="Catalog", binding=Binding("window", (0,), "page", "https://example.org/"),
                             elements=[self.field, self.other])
        self.reader = SearchReader(self.page)
        self.pixels = pixels_for(self.page)
        self.streams = Streams()
        self.ran: list[str] = []

    def run(self, lines: str, change: str = "") -> Report:
        search = self

        class SearchHands(Hands):
            def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
                result = super().run(action, snap, lang)
                if action.verb == "type":
                    search.typed(change)
                return result

        class SearchPlanner(Planner):
            def plan(self, *args: object, picture: str | None = None, **kwargs: object) -> Iterator[Action]:
                if not self.turns and lines.startswith("key"):
                    search.redraw(change)
                yield from super().plan(*args, picture=picture, **kwargs)

        hands = SearchHands(self.pixels)
        self.ran = hands.ran
        cache = ScreenCache(make_observer=self.streams)
        session = LocalSession(SearchPlanner([lines, "done"]), hands, self.reader, log=lambda *_: None,
                               settle_s=0, watch_factory=lambda: cache)
        session.picture_request = picture_request(self.reader, self.pixels, lambda: True)
        return session.handle("search the catalog", "en")

    def typed(self, change: str) -> None:
        self.field.value = "mechanical keyboard"
        if change != "silent":
            self.pixels.image.paste("black", (130, 213, 415, 262))
            self.pixels.image.paste("gray", (100, 285, 900, 430))
        if change in ("value", "silent"):
            self.field.value = "unrelated"
        if change == "focus":
            self.field.focused, self.other.focused = False, True
            self.other.value = self.field.value
        if change == "handle":
            self.field.handle = "replacement"
        if change == "page":
            self.reader.binding = replace(self.reader.binding, page="another")
        if change == "suggestion":
            self.other.role, self.other.selected = "AXRow", True

    def redraw(self, change: str) -> None:
        self.pixels.image.paste("black", (400, 220, 403, 252))
        if change == "layout":
            self.streams.latest().emit("AXLayoutChanged")
        if change == "dialog":
            self.streams.latest().emit("AXSheetCreated")
        if change == "value":
            self.field.value = "unrelated"
        if change == "motion":
            self.pixels.image.paste("black", (222, 210, 355, 277))


@pytest.mark.parametrize("long_page", [False, True])
def test_the_requested_enter_follows_a_verified_edit_and_autocomplete_redraw_once(long_page: bool) -> None:
    search = Search()
    search.reader.long_page = long_page
    report = search.run(f"{TYPE}\n{ENTER}\ndone")

    assert report.pictures and report.stale_dropped == 0
    assert search.ran == [TYPE, ENTER]


@pytest.mark.parametrize("change", ["focus", "value", "handle", "page", "silent", "suggestion"])
def test_enter_cannot_follow_an_unverified_edit(change: str) -> None:
    search = Search()
    search.run(f"{TYPE}\n{ENTER}", change)

    assert search.ran == [TYPE]


@pytest.mark.parametrize(("change", "ran"), [
    ("", [TYPE, ENTER]), ("value", [TYPE]), ("handle", [TYPE, ENTER]), ("page", [TYPE]),
])
def test_the_requested_enter_follows_a_verified_edit_of_a_plain_field(change: str, ran: list[str]) -> None:
    search = Search("AXTextField", "textfield")
    search.run(f"{TYPE}\n{ENTER}\ndone", change)

    assert search.ran == ran


@pytest.mark.parametrize("change", ["caret", "layout"])
def test_a_fresh_plan_can_submit_a_stable_query_despite_a_blinking_caret(change: str) -> None:
    search = Search()
    search.field.value = "mechanical keyboard"
    search.run(f"{ENTER}\ndone", change)

    assert search.ran == [ENTER]


@pytest.mark.parametrize(("change", "is_strict"), [("value", False), ("value", True), ("motion", True), ("dialog", True)])
def test_enter_on_a_replanned_query_still_rejects_destination_changes(
        change: str, is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", str(int(is_strict)))
    search = Search()
    search.field.value = "mechanical keyboard"
    search.run(ENTER, change)

    assert not search.ran


@pytest.mark.parametrize("change", ["motion", "dialog"])
def test_enter_runs_in_the_planned_field_with_the_planned_text_whatever_the_page_draws(change: str) -> None:
    search = Search()
    search.field.value = "mechanical keyboard"
    search.run(f"{ENTER}\ndone", change)

    assert search.ran == [ENTER]


def test_typing_alone_never_creates_an_enter() -> None:
    search = Search()
    search.run(f"{TYPE}\ndone")

    assert search.ran == [TYPE]


@pytest.mark.parametrize("key", ["cmd+enter", "shift+enter", "delete"])
def test_other_keys_cannot_use_the_query_exception(key: str) -> None:
    search = Search()
    search.run(f"{TYPE}\nkey {key}")

    assert search.ran == [TYPE]


def test_a_field_the_page_made_again_takes_no_enter_in_strict_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    search = Search("AXTextField", "textfield")
    search.run(f"{TYPE}\n{ENTER}\ndone", "handle")

    assert search.ran == [TYPE]
