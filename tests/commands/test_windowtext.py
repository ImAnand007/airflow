from __future__ import annotations

import pytest

from runtime import axtree
from runtime.session import Session
from runtime.snapshot import Snapshot
from tests.commands.test_document import COMMAND
from tests.commands.test_locallist import ListSession, run
from tests.support.axfakes import CountingAX, FakeReader, heavy_page


class Window(ListSession):
    role = "AXStaticText"
    prefix = ""
    region = "AXLandmarkNavigation"

    def nodes(self, step: int) -> dict[str, dict]:
        """Build a synthetic browser tab with a caption and one changing paragraph."""
        nodes = heavy_page()
        nodes["app"]["AXMenuBar"] = "menu"
        nodes["menu"] = {"AXRole": "AXMenuBar", "AXChildren": []}
        nodes["web"]["AXChildren"] = ["header", "main"]
        nodes["header"] = {"AXRole": "AXGroup", "AXSubrole": self.region, "AXChildren": ["caption"]}
        nodes["caption"] = {"AXRole": "AXStaticText", "AXValue": "Orion"}
        nodes["main"] = {"AXRole": "AXGroup", "AXSubrole": "AXLandmarkMain", "AXChildren": ["line", "topic"]}
        nodes["line"] = {"AXRole": "AXStaticText", "AXValue": f"Section {step}"}
        title = "Orion" if step == 3 else f"OrionX {step}"
        attribute = "AXValue" if self.role == "AXStaticText" else "AXTitle"
        nodes["topic"] = {"AXRole": self.role, "AXFrame": [90, 120, 320, 26], attribute: self.prefix + title}
        return nodes

    def _read_front(self, heard: object) -> Snapshot:
        original = self.reader
        self.reader = FakeReader(CountingAX(self.nodes(len(self.ex.ran))))
        try:
            return Session._read_front(self, heard)
        finally:
            self.reader = original


@pytest.mark.parametrize("role", ["AXLink", "AXHeading", "AXStaticText"])
@pytest.mark.parametrize("prefix", ["", "a" * 74 + " ", "b" * 99 + " "])
def test_the_local_reader_finds_complete_words_beyond_the_prompt_limit(role: str, prefix: str) -> None:
    session = Window()
    session.role = role
    session.prefix = prefix
    session.max_steps = 5

    report = run(session, COMMAND)

    assert not report.error and session.ex.ran == ["scroll down"] * 3


@pytest.mark.parametrize("region", ["AXLandmarkContentInfo", "AXLandmarkSearch", "AXLandmarkBanner"])
def test_a_shared_page_landmark_is_not_the_destination(region: str) -> None:
    session = Window()
    session.region = region

    assert not run(session, COMMAND).error
    assert session.ex.ran == ["scroll down"] * 3


def test_a_long_label_is_not_exposed_to_the_planner_by_default() -> None:
    session = Window()
    session.prefix = "a" * 99 + " "
    nodes = session.nodes(3)
    nodes["caption"]["AXValue"] = "Heading"

    snapshot = axtree.capture(FakeReader(CountingAX(nodes)), menus=False)

    assert "Orion" not in snapshot.serialize(values=True)


def test_a_shortened_row_label_cannot_override_the_complete_document_word() -> None:
    session = Window()
    session.role = "AXRow"
    session.prefix = "a" * 74 + " "
    session.max_steps = 5

    assert not run(session, COMMAND).error
    assert session.ex.ran == ["scroll down"] * 3


def test_a_cutoff_at_the_host_attribute_limit_is_not_a_word_boundary() -> None:
    session = Window()
    session.prefix = "a" * 194 + " "
    session.max_steps = 5

    assert run(session, COMMAND).error
    assert session.ex.ran == ["scroll down"] * 5
