from __future__ import annotations

import pytest

import tests.support.axfakes as F
from runtime import axtree, controlaction, livecontrol

Nodes = dict[str, dict[str, object]]
FRAME = [0, 0, 400, 300]


def _read(nodes: Nodes) -> axtree.Snapshot:
    return axtree.capture(F.FakeReader(F.CountingAX(nodes)), menus=False)


def _window(child: str) -> Nodes:
    return {"app": {"AXFocusedWindow": "window", "AXMenuBar": None},
            "window": {"AXRole": "AXWindow", "AXTitle": "Files", "AXFrame": FRAME, "AXChildren": [child]}}


def _columns(role: str = "AXTextField", **renamed: object) -> Nodes:
    """What a browser of columns answers: each column is a list, and an item of it is its own text."""
    return _window("browser") | {
        "browser": {"AXRole": "AXBrowser", "AXFrame": FRAME, "AXChildren": ["first", "second"]},
        "first": {"AXRole": "AXList", "AXFrame": [0, 0, 120, 280], "AXSelectedChildren": ["papers"],
                  "AXChildren": ["papers", "music"]},
        "second": {"AXRole": "AXList", "AXFrame": [120, 0, 120, 280], "AXSelectedChildren": [],
                   "AXChildren": ["letter"]},
        "papers": {"AXRole": role, "AXValue": "Papers", "AXFrame": [0, 0, 120, 24]},
        "music": {"AXRole": role, "AXValue": "Music", "AXFrame": [0, 24, 120, 24]},
        "letter": {"AXRole": role, "AXValue": "letter.txt", "AXFrame": [120, 0, 120, 24], **renamed}}


def _collection(**state: object) -> Nodes:
    """What a collection answers: its sections are lists, and an item is a box with no name around its content."""
    return _window("collection") | {
        "collection": {"AXRole": "AXList", "AXSubrole": "AXCollectionList", "AXFrame": FRAME, "AXChildren": ["section"],
                       "AXSelectedChildren": ["second"], **state},
        "section": {"AXRole": "AXList", "AXSubrole": "AXSectionList", "AXFrame": FRAME,
                    "AXChildren": ["first", "second"]},
        "first": {"AXRole": "AXGroup", "AXFrame": [0, 0, 60, 60], "AXChildren": ["first text"]},
        "first text": {"AXRole": "AXStaticText", "AXValue": "Beach", "AXFrame": [0, 40, 60, 20]},
        "second": {"AXRole": "AXGroup", "AXFrame": [80, 0, 60, 60], "AXChildren": ["second text"]},
        "second text": {"AXRole": "AXStaticText", "AXValue": "Forest", "AXFrame": [80, 40, 60, 20]}}


def _card(*names: str, **controls: dict[str, object]) -> Nodes:
    """The collection with other things inside its first item."""
    nodes = _collection() | {name: {"AXFrame": [0, 0, 20, 20], **control} for name, control in controls.items()}
    nodes["first"]["AXChildren"] = [*names, *controls]

    return nodes


def _form(**field: object) -> Nodes:
    """A native list that can choose one of its children, with a field of a form directly inside it."""
    return _window("list") | {
        "list": {"AXRole": "AXList", "AXFrame": FRAME, "AXSelectedChildren": [], "AXChildren": ["field"]},
        "field": {"AXRole": "AXTextField", "AXValue": "Ana", "AXFrame": [0, 0, 200, 24], **field}}


def _lines(snapshot: axtree.Snapshot) -> list[str]:
    return [element.line(values=True) for element in snapshot.elements]


@pytest.mark.parametrize("role", ["AXTextField", "AXStaticText"])
def test_the_items_of_every_column_are_listed_by_name_with_the_chosen_one(role: str) -> None:
    assert _lines(_read(_columns(role))) == ['#1 icon "Papers" selected', '#2 icon "Music"', '#3 icon "letter.txt"']


def test_an_item_that_is_being_renamed_stays_a_field() -> None:
    snapshot = _read(_columns(AXFocused=True))

    assert _lines(snapshot)[2] == '#3 textfield "" = "letter.txt" focused'


def test_a_protected_field_in_a_column_is_never_named_by_what_it_holds() -> None:
    assert "letter.txt" not in "".join(_lines(_read(_columns(AXSubrole="AXSecureTextField"))))


def test_a_field_with_a_label_in_a_column_stays_a_field() -> None:
    assert _lines(_read(_columns(AXTitle="Name")))[2] == '#3 textfield "Name" = "letter.txt"'


@pytest.mark.parametrize(("field", "line"), [
    ({"AXTitle": "First name"}, '#1 textfield "First name" = "Ana"'),
    ({"AXPlaceholderValue": "First name"}, '#1 textfield "First name" = "Ana"'),
    ({}, '#1 textfield "" = "Ana"')])
def test_a_field_directly_inside_a_list_that_is_no_column_stays_a_field(field: dict[str, object], line: str) -> None:
    assert _lines(_read(_form(**field))) == [line]


def test_a_text_directly_inside_a_list_that_is_no_column_is_only_text() -> None:
    snapshot = _read(_form(AXRole="AXStaticText"))

    assert not snapshot.elements and snapshot.texts == ["Ana"]


def test_an_item_of_a_column_keeps_what_its_field_holds_so_typed_text_replaces_it() -> None:
    item = _read(_columns()).elements[0]

    assert item.value == "Papers" and controlaction.holds_replaceable_value(item)


def test_the_items_of_a_collection_are_listed_by_what_they_show() -> None:
    assert _lines(_read(_collection())) == ['#1 icon "Beach"', '#2 icon "Forest" selected']


def test_what_a_list_that_chooses_nothing_holds_is_only_text() -> None:
    snapshot = _read(_collection(AXSelectedChildren=None))

    assert not snapshot.elements and snapshot.texts == ["Beach", "Forest"]


def test_an_item_whose_picture_has_its_name_is_listed_once() -> None:
    nodes = _collection()
    nodes["first"]["AXChildren"] = ["picture", "first text"]
    nodes["picture"] = {"AXRole": "AXImage", "AXDescription": "Beach", "AXFrame": [0, 0, 60, 40]}

    assert _lines(_read(nodes)) == ['#1 icon "Beach"', '#2 icon "Forest" selected']


@pytest.mark.parametrize("names", [(), ("first text",)])
def test_a_card_with_buttons_adds_no_item_named_by_them(names: tuple[str, ...]) -> None:
    nodes = _card(*names, delete={"AXRole": "AXButton", "AXTitle": "Delete"},
                  share={"AXRole": "AXButton", "AXTitle": "Share"})

    assert _lines(_read(nodes)) == ['#1 button "Delete"', '#2 button "Share"', '#3 icon "Forest" selected']


def test_a_card_with_a_button_named_by_its_content_adds_no_item() -> None:
    nodes = _card(delete={"AXRole": "AXButton", "AXChildren": ["delete text"]})
    nodes["delete text"] = {"AXRole": "AXStaticText", "AXValue": "Delete", "AXFrame": [0, 0, 20, 20]}

    assert _lines(_read(nodes)) == ['#1 button "Delete"', '#2 icon "Forest" selected']


def test_a_card_with_a_field_adds_no_item_named_by_what_the_field_holds() -> None:
    nodes = _card(field={"AXRole": "AXTextField", "AXValue": "Ana"})

    assert _lines(_read(nodes)) == ['#1 textfield "" = "Ana"', '#2 icon "Forest" selected']


def test_an_item_whose_picture_has_no_name_is_listed_by_its_text() -> None:
    nodes = _card("first text", picture={"AXRole": "AXImage"})

    assert _lines(_read(nodes)) == ['#1 icon "Beach"', '#2 icon "Forest" selected']


@pytest.mark.parametrize("nodes", [_columns(), _collection()])
def test_an_item_is_still_the_same_only_while_it_shows_its_name(nodes: Nodes) -> None:
    item = _read(nodes).elements[0]
    accessibility = F.CountingAX(nodes)

    assert livecontrol.still_same(accessibility, item)

    shown = nodes[str(item.handle)] if item.role == "AXTextField" else nodes["first text"]
    shown["AXValue"] = "another"
    assert not livecontrol.still_same(accessibility, item)


@pytest.mark.parametrize("role", ["AXTextField", "AXStaticText"])
@pytest.mark.parametrize("name", ["quarterly report " * 4 + ".txt", "n" * 61, "n" * 80, "n" * 150, "a | b.txt"])
def test_an_item_of_a_column_with_a_long_or_odd_name_is_still_the_same(role: str, name: str) -> None:
    nodes = _columns(role, AXValue=name)
    item = _read(nodes).elements[2]

    assert item.kind == "icon" and livecontrol.still_same(F.CountingAX(nodes), item)


def test_two_long_names_that_differ_only_near_the_end_are_not_the_same_item() -> None:
    nodes = _columns(AXValue="n" * 65 + " one.txt")
    item = _read(nodes).elements[2]

    nodes["letter"]["AXValue"] = "n" * 65 + " two.txt"

    assert not livecontrol.still_same(F.CountingAX(nodes), item)


def test_an_item_of_a_collection_with_a_long_name_is_still_the_same() -> None:
    nodes = _collection()
    nodes["first text"]["AXValue"] = "a long name of a beach " * 5

    assert livecontrol.still_same(F.CountingAX(nodes), _read(nodes).elements[0])
