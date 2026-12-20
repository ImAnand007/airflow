import pytest

from runtime import look, pointrules, pointwords, surfacewords, vision
from runtime.actions import parse_line
from runtime.snapshot import Element, Snapshot


@pytest.mark.parametrize("width", [790, 800, 1400])
@pytest.mark.parametrize("line", ["press #1 100 120", "drag #1 50 80 100 120"])
@pytest.mark.parametrize("name", ["E4", "J12", "Rotate"])
def test_named_points_work_independently_of_surface_proportions(width: int, line: str, name: str) -> None:
    surface = Element(1, "AXImage", "canvas", "", frame=[0, 0, width, 800], seen=True)
    screen = Snapshot(app={"pid": 1}, elements=[surface])

    judged = pointrules.judge(parse_line(line), screen, surface, None, read=lambda *_: pointwords.Under(words=name))

    assert not judged.failure and not judged.risk


@pytest.mark.parametrize("name", ["E4", "R9", "B21"])
def test_a_short_visible_identifier_can_be_pressed_by_its_full_name(name: str) -> None:
    box = [25, 30, 50, 20]

    assert surfacewords.named([(name, box)], {name.lower()}) == (name, box)
    assert surfacewords.named([("Move", box)], {"move", name.lower()}) is None


def test_hidden_controls_do_not_prevent_reading_visible_pixels() -> None:
    rows = [Element(number, "AXButton", "button", "Action", offscreen=True) for number in range(1, 15)]
    rows.append(Element(15, "AXButton", "button", "Disabled", enabled=False))
    screen = Snapshot(app={"pid": 42}, elements=rows)
    assert vision.needed(screen)
    added = vision.augment(screen, grab=lambda pid: (object(), [0, 0, 800, 600]),
                           read=lambda *args: [("Action", [0.1, 0.2, 0.3, 0.1]), ("Disabled", [0.5, 0.2, 0.3, 0.1])],
                           allowed=lambda: True)
    assert added == 1 and screen.elements[-1].label == "Action"


def test_multiple_surfaces_keep_the_whole_view() -> None:
    areas = [Element(number, "AXImage", "canvas", "", frame=[number * 500, 0, 500, 400]) for number in (1, 2)]
    shown, whole = look._shown(Snapshot(app={}, elements=areas), [0, 0, 1500, 400])
    assert whole and shown.frame == [0, 0, 1500, 400]
