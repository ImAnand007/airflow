import pytest

from runtime.progress.goals import Outcome, parse_goal
from runtime.snapshot import Snapshot
from tests.accessibility.test_controls import read, window


def _screen(role: str, subrole: str = "", repeated: bool = False) -> Snapshot:
    nodes = window(["heading", "paragraph"])
    nodes["heading"] = {"AXRole": role, "AXSubrole": subrole, "AXChildren": ["title"]}
    nodes["title"] = {"AXRole": "AXStaticText", "AXValue": "Orion"}
    nodes["paragraph"] = {"AXRole": "AXStaticText", "AXValue": "Orion" if repeated else "First paragraph"}

    return read(nodes)


@pytest.mark.parametrize(("role", "subrole"), [
    ("AXGroup", "AXLandmarkNavigation"),
    ("AXGroup", "AXLandmarkSearch"),
    ("AXGroup", "AXLandmarkBanner"),
    ("AXButton", ""),
    ("AXTextField", ""),
])
def test_a_control_or_navigation_caption_is_not_document_evidence(role: str, subrole: str) -> None:
    goal = parse_goal("Scroll until you see Orion", "en")
    snapshot = _screen(role, subrole)

    assert goal.inspect(snapshot) == Outcome.PENDING


def test_a_duplicate_in_the_body_is_evidence_even_if_the_caption_was_read_first() -> None:
    goal = parse_goal("Scroll until you see Orion", "en")
    snapshot = _screen("AXGroup", "AXLandmarkNavigation", repeated=True)

    assert snapshot.texts == ["Orion"]
    assert goal.inspect(snapshot) == Outcome.REACHED


def test_a_heading_in_the_main_document_is_evidence() -> None:
    goal = parse_goal("Scroll until you see Orion", "en")

    assert goal.inspect(_screen("AXGroup", "AXLandmarkMain")) == Outcome.REACHED
