import pytest

from runtime.actions import Action, parse_line
from runtime.snapshot import Element, Snapshot
from runtime.surface import SURFACE_KIND
from runtime.world.controls import MAX_APPEARED, appeared, describe, is_shown, named, resolve

ROLES = {"button": "AXButton", "textfield": "AXTextField", "row": "AXRow", "menu": "AXMenuItem", "link": "AXLink",
         "menuitem": "AXMenuItem", SURFACE_KIND: "AXCanvas"}


def element(kind: str, label: str, **state) -> Element:
    return Element(0, ROLES[kind], kind, label, handle=object(), **state)


def screen(*elements: Element) -> Snapshot:
    for number, one in enumerate(elements, 1):
        one.id = number

    return Snapshot({"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 7}, elements=list(elements))


def named_line(line: str, snapshot: Snapshot) -> str | None:
    found = named(parse_line(line), snapshot)
    return None if found is None else found.line()


def resolved_line(line: str, snapshot: Snapshot) -> str | None:
    found = resolve(parse_line(line), snapshot)
    return None if found is None else found.line()


def test_a_described_control_reads_back_as_the_same_control():
    odd = element("button", 'Say "hi" \\ now')

    control = parse_line(f"press {describe(odd)}")

    assert describe(element("button", "Save")) == 'button "Save"'
    assert is_shown(control, screen(odd))


@pytest.mark.parametrize("line, expected", [
    ("press #1", 'press button "Save"'),
    ('type #2 "Ana"', 'type textfield "Name" "Ana"'),
    ("focus #2", 'focus textfield "Name"'),
    ("press #3", 'press menu "File > New"'),
])
def test_a_line_that_ran_is_named_by_its_control(line, expected):
    snapshot = screen(element("button", "Save"), element("textfield", "Name"), element("menu", "File > New"))

    assert named_line(line, snapshot) == expected


@pytest.mark.parametrize("line", ["key cmd+shift+n", 'open_url "https://example.com"', "tab new", 'press button "Save"',
                                  'run "create folder" "Ana"', 'type "Ana"'])
def test_a_line_without_an_id_stays_as_it_is(line):
    assert named_line(line, screen()) == line


@pytest.mark.parametrize("line, elements", [
    ("press #1 10 20", [element("button", "Save")]),
    ("scroll #1", [element("button", "Save")]),
    ("drag #1 #2", [element("row", "One"), element("row", "Two")]),
    ("press #1", [element("button", "")]),
    ("press #1", [element("button", "x" * 81)]),
    ("press #1", [element("button", "Save", secure=True)]),
    ("press #1", [element("button", "Save", seen=True)]),
    ("press #1", [element("button", "Save", enabled=False)]),
    ("press #1", [element("button", "Save"), element("button", "save")]),
    ("press #1", [element("button", "Ana: see you at nine", child_derived=True)]),
    ("press #9", [element("button", "Save")]),
])
def test_a_control_that_could_not_be_found_again_is_not_named(line, elements):
    assert named_line(line, screen(*elements)) is None


def test_a_row_is_named_by_its_first_column():
    row = element("row", "report.pdf | Today at 17:10 | 3 KB", child_derived=True)

    assert named_line("open #1", screen(row)) == 'open row "report.pdf"'
    assert resolved_line('open row "report.pdf"', screen(row)) == "open #1"
    assert resolved_line('open row "report.pdf | Today at 17:10 | 3 KB"', screen(row)) == "open #1"


def test_two_rows_with_the_same_first_column_are_not_told_apart():
    rows = [element("row", f"Ana | {text}", child_derived=True) for text in ("hello", "bye")]

    assert resolved_line('open row "Ana"', screen(*rows)) is None


def test_a_bare_key_is_tied_to_the_control_that_has_the_keyboard():
    snapshot = screen(element("textfield", "Search", focused=True), element("button", "Save"))

    assert named_line("key enter", snapshot) == 'key enter on textfield "Search"'
    assert named_line("key shift+tab", snapshot) == 'key shift+tab on textfield "Search"'


@pytest.mark.parametrize("elements", [
    [element("textfield", "Search")],
    [element("textfield", "", focused=True)],
    [element("textfield", "One", focused=True), element("row", "Two", focused=True)],
])
def test_a_bare_key_without_one_named_control_under_the_keyboard_is_not_named(elements):
    assert named_line("key enter", screen(*elements)) is None


def test_text_for_the_unlabeled_field_with_the_keyboard_needs_no_name():
    assert named_line('type #1 "Ana"', screen(element("textfield", "", focused=True))) == 'type "Ana"'
    assert named_line('type #1 "Ana"', screen(element("textfield", ""))) is None


def test_a_name_resolves_without_case_accents_or_punctuation():
    snapshot = screen(element("button", "Añadir…"), element("menuitem", "Rename"), element("menu", "File > Rename"))

    assert resolved_line('press button "anadir"', snapshot) == "press #1"
    assert resolved_line('press menuitem "Rename"', snapshot) == "press #2"


def test_an_item_of_the_closed_menu_bar_never_stands_for_an_open_menu():
    snapshot = screen(element("menu", "Rename"))

    assert resolved_line('press menuitem "Rename"', snapshot) is None
    assert resolved_line('press menu "Rename"', snapshot) == "press #1"


@pytest.mark.parametrize("line, elements", [
    ('press button "Save"', []),
    ('press button "Save"', [element("button", "Save", enabled=False)]),
    ('press button "Save"', [element("button", "Save"), element("button", "Save")]),
    ('press button "Save"', [element("button", "Save"), element("button", "Save", enabled=False)]),
    ('press button "Zoom +"', [element("button", "Zoom +", enabled=False), element("button", "Zoom -")]),
    ('press button "+"', [element("button", "-")]),
    ('press button "Zoom +"', [element("button", "Zoom -")]),
    ('press button "+5"', [element("button", "-5")]),
    ('press menuitem "C"', [element("menuitem", "C#")]),
    ('press button "Save"', [element("link", "Save")]),
    ('type textfield "Code" "1"', [element("textfield", "Code", secure=True)]),
    ('key enter on textfield "Name"', [element("textfield", "Name"), element("textfield", "Other", focused=True)]),
    ('type "Ana"', [element("textfield", "Name")]),
    ('type "Ana"', [element("row", "Name", focused=True)]),
    ('type "Ana"', [element("textfield", "Name", focused=True, secure=True)]),
    ('type "Ana"', [element("textfield", "Name", focused=True, enabled=False)]),
    ("paste", [element("textfield", "Name")]),
    ("press #1", [element("button", "Save")]),
    ('run "create folder"', [element("button", "Save")]),
])
def test_a_line_that_would_be_a_guess_does_not_resolve(line, elements):
    assert resolved_line(line, screen(*elements)) is None


def test_names_that_differ_only_in_a_sign_are_told_apart():
    snapshot = screen(element("menuitem", "C"), element("menuitem", "C++"), element("menuitem", "C#"))

    assert [named_line(f"press #{number}", snapshot) for number in (1, 2, 3)] == [
        'press menuitem "C"', 'press menuitem "C++"', 'press menuitem "C#"']


def test_an_empty_name_matches_nothing():
    unnamed = Action("press", kind="textfield", label="")

    assert resolve(unnamed, screen(element("textfield", ""))) is None


def test_a_key_resolves_to_a_plain_key_when_its_control_has_the_keyboard():
    snapshot = screen(element("textfield", "Name", focused=True))

    assert resolved_line('key enter on textfield "Name"', snapshot) == "key enter"
    assert resolved_line('type "Ana"', snapshot) == 'type "Ana"'


def test_only_new_visible_controls_appeared_with_content_last():
    before = screen(element("button", "New"))
    after = screen(element("row", "Groceries"), element("button", "New"), element("button", "Done"),
                   element("menu", "File > New"), element("textfield", "Code", secure=True), element("textfield", ""),
                   element("link", "Below", offscreen=True), element("button", "Done"),
                   element(SURFACE_KIND, "drawing surface 900 wide 600 high"))

    assert appeared(before, after) == ('button "Done"', 'row "Groceries"')


def test_what_appeared_is_bounded_and_keeps_the_controls():
    rows = [element("row", f"File {number}") for number in range(40)]

    news = appeared(screen(), screen(*rows, element("button", "Done")))

    assert len(news) == MAX_APPEARED
    assert news[0] == 'button "Done"'
