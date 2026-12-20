from runtime import droprisk, ground, pointrules, pointwords
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.safety import classify



def surface(frame: list[float], label: str = "drawing surface") -> Element:
    return Element(1, "AXImage", "canvas", label, frame=frame, seen=True)


# ---------------------------------------------------------- ambiguous or missing name anchors
def test_two_controls_that_share_a_name_are_one_anchor_not_a_tie() -> None:
    same = [Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0]),
            Element(3, "AXStaticText", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])]
    snap = Snapshot(app={"pid": 7}, elements=same)

    assert ground.anchor_label(snap, (140.0, 115.0)) == "Enviar"


def test_two_controls_with_different_names_at_a_point_are_still_a_tie() -> None:
    different = [Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0]),
                 Element(3, "AXButton", "button", "Cancelar", frame=[100.0, 100.0, 80.0, 30.0])]
    snap = Snapshot(app={"pid": 7}, elements=different)

    assert ground.anchor_label(snap, (140.0, 115.0)) == ""


def test_a_point_covered_by_two_same_named_controls_is_judged_by_that_name() -> None:
    board = surface([0.0, 0.0, 600.0, 400.0])
    first = Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])
    second = Element(3, "AXStaticText", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])
    snap = Snapshot(app={"pid": 7}, elements=[board, first, second])

    judged = pointrules.judge(parse_line("press #1 140 115"), snap, board, None, read=lambda *_: pointwords.Under())

    assert judged.failure == "" and judged.risk is not None and judged.risk.what == "Enviar"


# ---------------------------------------------------------------- repeating unverified drag
def test_an_offset_drop_over_nothing_is_not_verified() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30], handle="source")
    action = Action("drag", target=1, dx=500, dy=500)

    assert droprisk.offset_matches(action, _finder(source), _finder(source)) is False


def test_an_offset_drop_that_still_lands_on_its_named_folder_is_verified() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30], handle="source")
    folder = Element(2, "AXRow", "row", "Downloads", frame=[210, 10, 50, 30], handle="folder")
    action = Action("drag", target=1, dx=200, dy=0)

    assert droprisk.offset_matches(action, _finder(source, folder), _finder(source, folder)) is True


def _finder(*elements: Element) -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.finder"}, elements=list(elements))


def test_an_offset_installation_drop_still_asks() -> None:
    source = Element(1, "AXRow", "row", "Example.app", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", "Applications", frame=[110, 10, 50, 30])

    risk = classify(Action("drag", target=1, dx=100, dy=0), _finder(source, folder))

    assert risk is not None and risk.kind == "install"


def test_a_named_installation_drop_still_asks() -> None:
    source = Element(1, "AXRow", "row", "Example.app", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", "Aplicaciones", frame=[110, 10, 50, 30])

    risk = classify(Action("drag", target=1, target2=2), _finder(source, folder))

    assert risk is not None and risk.kind == "install"
