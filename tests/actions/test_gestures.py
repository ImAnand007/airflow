"""An element's own menu (`menu #N`) and selecting words inside a text (`select_text`).

Every test uses fakes: the accessibility tree is a dictionary, the pointer and the keys are
recorded, and no menu, document or window of this machine is touched.
"""
import pytest

from runtime import axtree, keys, menucontrols
from runtime.actions import ParseError, TREE_CHANGING, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, REFUSED, STALE, STOPPED, Executor
from runtime.safety import AllowAll, DenyAll, StopFlag, classify


class FakeAS:
    """The two accessibility calls the executor makes itself."""

    def __init__(self, ax):
        self.ax = ax
        self.performed: list = []

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, list(self.ax.nodes.get(handle, {}).get("actions", ()))

    def AXUIElementPerformAction(self, handle, name):
        self.performed.append((handle, name))
        if name not in self.ax.nodes.get(handle, {}).get("actions", ()):
            return -25206
        hook = self.ax.on_action.get((handle, name))
        if hook:
            hook()
        return 0


class FakeAX:
    """A tree of nodes by handle: {"AXRole", "AXTitle", "AXChildren", "AXParent", "actions", ...}."""

    def __init__(self, nodes):
        self.nodes = nodes
        self.on_action: dict = {}
        self.AS = FakeAS(self)
        self.sets: list = []
        self.refuse_set: set = set()
        self.hit = None

    def attr_raw(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attr(self, handle, name):
        return self.nodes.get(handle, {}).get(name)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {n: node[n] for n in names if n in node}

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name in self.refuse_set:
            return -25200
        node = self.nodes.setdefault(handle, {})
        if name == "AXSelectedTextRange":
            location, length = value
            units = node["AXValue"].encode("utf-16-le")
            node["AXSelectedText"] = units[location * 2:(location + length) * 2].decode("utf-16-le")
        else:
            node[name] = value
        return 0

    def app_element(self, pid):
        return f"app{pid}"

    def element_at(self, pid, x, y):
        return self.hit


class FakeReader:
    def __init__(self, nodes):
        self.ax = FakeAX(nodes)


class Hands:
    def __init__(self):
        self.clicks, self.presses = [], []

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        self.clicks.append((x, y, button))
        return True

    def press(self, combo, should_stop=None):
        self.presses.append(combo)
        return True

    def glide_to(self, x, y, ms=180, should_stop=None): return True


@pytest.fixture
def hands(monkeypatch):
    h = Hands()
    monkeypatch.setattr(keys, "press", h.press)
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)
    monkeypatch.setattr("runtime.executor.MENU_WAIT_S", 0.0)
    monkeypatch.setattr("runtime.executor.TEXT_ARRIVES_S", 0.0)
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr(Executor, "_text_range", staticmethod(lambda location, length: (location, length)))
    axtree.forget_context_menu()
    yield h
    axtree.forget_context_menu()


def snap(*elements, bundle="com.apple.TextEdit"):
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 7}, elements=list(elements))


def item(title, **kw):
    return {"AXRole": "AXMenuItem", "AXTitle": title, **kw}


# ---- the action lines ---------------------------------------------------------------------

def test_the_lines_are_read_and_written_back():
    assert parse_line("menu #3").line() == "menu #3"
    assert parse_line('select_text "hola che"').line() == 'select_text "hola che"'
    a = parse_line('select_text #4 "un \\"dicho\\""')
    assert (a.verb, a.target, a.text) == ("select_text", 4, 'un "dicho"')
    assert parse_line(a.line()) == parse_line('select_text #4 "un \\"dicho\\""')


@pytest.mark.parametrize("line", ["menu", 'menu "x"', 'menu #3 "x"', "select_text", "select_text #3", 'select_text ""'])
def test_malformed_lines_are_rejected(line):
    with pytest.raises(ParseError):
        parse_line(line)


def test_a_menu_changes_the_screen_and_a_selection_does_not():
    assert "menu" in TREE_CHANGING and "select_text" not in TREE_CHANGING


# ---- menu #N ------------------------------------------------------------------------------

def text_area(nodes=None):
    nodes = nodes if nodes is not None else {}
    nodes.update({"ta": {"AXRole": "AXTextArea", "AXParent": "win", "actions": ("AXShowMenu",), "AXFocused": True,
                         "AXValue": "Primera línea. La segunda tiene una palabra importante."},
                  "win": {"AXRole": "AXWindow"}})
    el = Element(id=1, role="AXTextArea", kind="textarea", label="", frame=[100.0, 100.0, 400.0, 200.0],
                 handle="ta", focused=True)
    return nodes, el


def test_the_menu_is_asked_for_through_accessibility_and_nothing_is_clicked(hands):
    nodes, el = text_area()
    nodes.update(m={"AXRole": "AXMenu", "AXChildren": ["mi"]}, mi=item("Cortar"))
    reader = FakeReader(nodes)
    reader.ax.on_action[("ta", "AXShowMenu")] = lambda: nodes["ta"].update(AXChildren=["m"])
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == DONE and r.fallback is None
    assert reader.ax.AS.performed == [("ta", "AXShowMenu")]
    assert hands.clicks == []
    assert axtree.context_menu_owners() == ["ta", "ta"]


def test_a_row_is_selected_and_its_list_shows_the_menu(hands):
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "dos.txt", "AXParent": "list", "actions": ("AXShowDefaultUI",)},
             "list": {"AXRole": "AXOutline", "AXParent": "win", "actions": ("AXShowMenu",)},
             "win": {"AXRole": "AXWindow"}, "m": {"AXRole": "AXMenu", "AXChildren": ["mi"]}, "mi": item("Cortar")}
    reader = FakeReader(nodes)
    reader.ax.on_action[("list", "AXShowMenu")] = lambda: nodes["list"].update(AXChildren=["m"])
    el = Element(id=1, role="AXRow", kind="row", label="dos.txt", frame=[10.0, 10.0, 300.0, 20.0], handle="row")
    r = Executor(reader, AllowAll(), input_device=hands).run(
        parse_line("menu #1"), snap(el, bundle="com.apple.finder"), "es")
    assert r.status == DONE
    assert ("list", "AXSelectedRows", ["row"]) in reader.ax.sets          # the menu is about this row
    assert reader.ax.AS.performed == [("list", "AXShowMenu")]
    assert hands.clicks == [] and axtree.context_menu_owners() == ["row", "list"]


def button(nodes, actions=("AXPress",)):
    nodes.update({"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXParent": "win", "actions": actions},
                  "win": {"AXRole": "AXWindow"}})
    return Element(id=1, role="AXButton", kind="button", label="Archivo", frame=[100.0, 100.0, 40.0, 20.0], handle="b")


def test_without_a_menu_action_it_is_a_secondary_click_where_the_element_still_is(hands):
    nodes = {"m": {"AXRole": "AXMenu", "AXChildren": ["mi"]}, "mi": item("Cortar")}
    el = button(nodes)
    reader = FakeReader(nodes)
    reader.ax.hit = "b"
    click = hands.click

    def click_opens(x, y, count=1, should_stop=None, button="left", settle_s=0.04):
        nodes["win"]["AXChildren"] = ["m"]                 # this app hangs the menu from the window
        return click(x, y, count, should_stop, button, settle_s)

    hands.click = click_opens
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == DONE and r.fallback == "pixel"
    assert hands.clicks == [(120.0, 110.0, "right")]
    assert axtree.context_menu_owners() == ["b", "win"]


def test_nothing_is_clicked_when_something_else_is_at_its_place(hands):
    nodes = {"other": {"AXRole": "AXButton", "AXTitle": "Borrar todo"}}
    el = button(nodes)
    reader = FakeReader(nodes)
    reader.ax.hit = "other"
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == FAILED and hands.clicks == [] and not axtree._CONTEXT


def test_a_menu_that_cannot_be_read_is_closed_and_the_action_fails(hands):
    nodes = {}
    el = button(nodes)
    reader = FakeReader(nodes)
    reader.ax.hit = "b"
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == FAILED and "no readable menu" in r.detail
    assert hands.clicks == [(120.0, 110.0, "right")]
    assert hands.presses == ["escape"]                     # whatever opened does not stay open unseen
    assert not axtree._CONTEXT


def test_a_menu_asked_for_that_never_opens_fails_without_keys(hands):
    nodes, el = text_area()
    r = Executor(FakeReader(nodes), AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == FAILED and hands.presses == [] and hands.clicks == []


def test_an_element_that_changed_is_not_asked_for_its_menu(hands):
    nodes = {}
    el = button(nodes)
    nodes["b"]["AXTitle"] = "Otra cosa"
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == STALE and reader.ax.AS.performed == [] and hands.clicks == []


def test_what_was_read_from_the_pixels_has_no_menu(hands):
    el = Element(id=1, role="AXButton", kind="button", label="Icono", frame=[1.0, 1.0, 9.0, 9.0], seen=True)
    r = Executor(FakeReader({}), AllowAll(), input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == FAILED and hands.clicks == []


def test_a_stop_before_the_menu_touches_nothing(hands):
    nodes, el = text_area()
    reader = FakeReader(nodes)
    stop = StopFlag()
    stop.set()
    r = Executor(reader, AllowAll(), stop, input_device=hands).run(parse_line("menu #1"), snap(el), "es")
    assert r.status == STOPPED and reader.ax.AS.performed == []


# ---- the open menu in what is read of the screen --------------------------------------------

def open_menu_nodes():
    return {
        "owner": {"AXRole": "AXOutline", "AXChildren": ["x", "m"]},
        "x": {"AXRole": "AXRow"},
        "m": {"AXRole": "AXMenu", "AXChildren": ["i1", "i2", "sep", "i3", "alt", "i4", "i5"]},
        "i1": item("Abrir"),
        "i2": item("Abrir con", AXChildren=["sub"]),
        "sub": {"AXRole": "AXMenu", "AXChildren": ["s1", "s2"]},
        "s1": item("Vista Previa.app"), "s2": item("Safari.app"),
        "sep": item(""),
        "i3": item("Duplicar"),
        "alt": item("Duplicar exactamente", AXMenuItemPrimaryUIElement="i3"),
        "i4": item("Pegar", AXEnabled=False),
        "i5": item("Ordenar por nombre", AXMenuItemMarkChar="✓"),
    }


def test_the_items_of_the_open_menu_are_listed_one_level_of_submenus_deep():
    reader = FakeReader(open_menu_nodes())
    axtree.note_context_menu("owner")
    try:
        got = axtree._context_items(reader)
    finally:
        axtree.forget_context_menu()
    assert [(" > ".join(p), h, on, mark) for p, h, on, mark in got] == [
        ("Abrir", "i1", True, False),
        ("Abrir con > Vista Previa.app", "s1", True, False),
        ("Abrir con > Safari.app", "s2", True, False),
        ("Duplicar", "i3", True, False),                  # not its held-key variant, not the separator
        ("Pegar", "i4", False, False),
        ("Ordenar por nombre", "i5", True, True),
    ]


def test_a_menu_that_closed_is_forgotten():
    nodes = open_menu_nodes()
    nodes["owner"]["AXChildren"] = ["x"]
    axtree.note_context_menu("owner")
    assert axtree._context_items(FakeReader(nodes)) == []
    assert not axtree._CONTEXT


def test_a_long_submenu_and_a_long_menu_are_cut():
    nodes = {"owner": {"AXChildren": ["m"]}, "m": {"AXRole": "AXMenu", "AXChildren": ["p"] + [f"i{n}" for n in range(100)]},
             "p": item("Abrir con", AXChildren=["sub"]),
             "sub": {"AXRole": "AXMenu", "AXChildren": [f"s{n}" for n in range(40)]}}
    nodes.update({f"i{n}": item(f"Cosa {n}") for n in range(100)})
    nodes.update({f"s{n}": item(f"App {n}") for n in range(40)})
    axtree.note_context_menu("owner")
    try:
        got = axtree._context_items(FakeReader(nodes))
    finally:
        axtree.forget_context_menu()
    assert len([p for p, *_ in got if p[0] == "Abrir con"]) == menucontrols.MOST_SUBMENU_ITEMS
    assert len(got) == menucontrols.MOST_ITEMS


def menu_snapshot():
    els = [Element(id=n, role="AXButton", kind="button", label=f"Botón {n}") for n in range(1, 301)]
    els.append(Element(id=301, role="AXMenuItem", kind="menuitem", label="Renombrar", region="context"))
    els.append(Element(id=302, role="AXMenuItem", kind="menuitem", label="Comprimir “informe.pdf”", region="context"))
    return Snapshot(app={"name": "Finder"}, window="Documentos", elements=els, context_menu=True)


def test_the_items_come_first_so_a_long_window_cannot_push_them_out():
    lines = menu_snapshot().serialize(max_elements=220).splitlines()
    assert lines[1] == '#301 menuitem "Renombrar"' and lines[2].startswith("#302 menuitem")
    assert len(lines) == 221


def test_the_form_without_content_keeps_the_names_of_the_items_out():
    text = menu_snapshot().serialize(private=True)
    assert "#302 menuitem" in text and "informe.pdf" not in text and "Renombrar" not in text


def test_an_item_of_the_open_menu_is_recognised_when_pressed(hands):
    nodes = {"it": item("Vista Previa.app", actions=("AXPress",))}
    reader = FakeReader(nodes)
    el = Element(id=1, role="AXMenuItem", kind="menuitem", label="Abrir con > Vista Previa.app", handle="it", region="context")
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line("press #1"), snap(el), "es")
    assert r.status == DONE and reader.ax.AS.performed == [("it", "AXPress")]


# ---- what an item of a menu deletes is still asked about ------------------------------------

@pytest.mark.parametrize("label", ["Transferir al basurero", "Mover al basurero", "Trasladar a la papelera", "Move to Trash"])
def test_moving_to_the_trash_from_a_menu_is_asked_about(hands, label):
    nodes = {"it": item(label, actions=("AXPress",))}
    reader = FakeReader(nodes)
    el = Element(id=1, role="AXMenuItem", kind="menuitem", label=label, handle="it", region="context")
    s = snap(el, bundle="com.apple.finder")
    assert classify(parse_line("press #1"), s).kind == "delete"
    r = Executor(reader, DenyAll(), input_device=hands).run(parse_line("press #1"), s, "es")
    assert r.status == REFUSED and reader.ax.AS.performed == []


@pytest.mark.parametrize("trash", ["Basurero", "Papelera", "Trash", "Bin"])
def test_dropping_onto_the_trash_is_asked_about_whatever_this_system_calls_it(trash):
    s = snap(Element(id=1, role="AXRow", kind="row", label="dos.txt"),
             Element(id=2, role="AXDockItem", kind="dockitem", label=trash), bundle="com.apple.finder")
    risk = classify(parse_line("drag #1 #2"), s)
    assert risk is not None and risk.kind == "delete" and risk.what == trash


def test_a_folder_that_only_mentions_the_trash_is_not_the_trash():
    s = snap(Element(id=1, role="AXRow", kind="row", label="dos.txt"),
             Element(id=2, role="AXRow", kind="row", label="Fotos del basurero municipal"), bundle="com.apple.finder")
    assert classify(parse_line("drag #1 #2"), s) is None


def test_showing_a_menu_is_not_a_risk_by_itself():
    nodes, el = text_area()
    assert classify(parse_line("menu #1"), snap(el)) is None
    assert classify(parse_line('select_text "palabra"'), snap(el)) is None


# ---- select_text ----------------------------------------------------------------------------

def test_the_words_are_selected_in_the_text_that_has_the_keyboard_and_read_back(hands):
    nodes, el = text_area()
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll()).run(parse_line('select_text "palabra importante"'), snap(el), "es")
    assert r.status == DONE and r.detail == "selected"
    assert nodes["ta"]["AXSelectedText"] == "palabra importante"
    assert hands.clicks == [] and hands.presses == []      # no pointer, no keys


def test_the_range_is_counted_the_way_accessibility_counts(hands):
    nodes, el = text_area()
    nodes["ta"]["AXValue"] = "Un 😀 emoji y después el précio final."
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll()).run(parse_line('select_text "précio final"'), snap(el), "es")
    assert r.status == DONE and nodes["ta"]["AXSelectedText"] == "précio final"
    before = "Un 😀 emoji y después el "
    assert len(before) == 24                               # characters, as Python counts them
    assert reader.ax.sets[-1] == ("ta", "AXSelectedTextRange", (25, 12))   # the emoji counts as two


@pytest.mark.parametrize("asked", ["PALABRA Importante", "palabra   importante", "palabra\nimportante"])
def test_case_and_spacing_do_not_have_to_match(hands, asked):
    nodes, el = text_area()
    a = parse_line("select_text " + '"' + asked.replace("\n", " ") + '"')
    r = Executor(FakeReader(nodes), AllowAll()).run(a, snap(el), "es")
    assert r.status == DONE and nodes["ta"]["AXSelectedText"] == "palabra importante"


def test_words_that_are_not_there_fail_and_select_nothing(hands):
    nodes, el = text_area()
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll()).run(parse_line('select_text "no está"'), snap(el), "es")
    assert r.status == FAILED and "not on screen as written" in r.detail and reader.ax.sets == []


def test_a_named_field_that_already_has_the_keyboard_is_not_refocused(hands):
    nodes, _ = text_area({"app7": {"AXRole": "AXApplication", "AXFocusedUIElement": "ta"}})
    nodes["ta"]["AXTitle"] = "Cuerpo"
    el = Element(id=4, role="AXTextArea", kind="textarea", label="Cuerpo", frame=[1.0, 1.0, 50.0, 50.0], handle="ta")
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll(), input_device=hands).run(parse_line('select_text #4 "segunda"'), snap(el), "es")
    assert r.status == DONE and nodes["ta"]["AXSelectedText"] == "segunda"
    assert not any(name == "AXFocused" for _, name, _ in reader.ax.sets)


def test_what_a_secure_field_holds_is_never_read(hands):
    nodes = {"pw": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXFocused": True,
                    "AXValue": "hunter2 secreto"}}
    el = Element(id=1, role="AXTextField", kind="securefield", label="", subrole="AXSecureTextField",
                 secure=True, handle="pw", focused=True)
    reader = FakeReader(nodes)
    for line in ('select_text "hunter2"', 'select_text #1 "hunter2"'):
        r = Executor(reader, AllowAll()).run(parse_line(line), snap(el), "es")
        assert r.status in (FAILED, REFUSED)
    assert not any(name == "AXSelectedTextRange" for _, name, _ in reader.ax.sets)


def test_a_field_the_system_says_is_secure_is_not_read_either(hands, monkeypatch):
    nodes, el = text_area()
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: True))
    reader = FakeReader(nodes)
    r = Executor(reader, AllowAll()).run(parse_line('select_text "palabra"'), snap(el), "es")
    assert r.status in (FAILED, REFUSED)
    assert not any(name == "AXSelectedTextRange" for _, name, _ in reader.ax.sets)


def test_a_text_that_does_not_let_itself_be_selected_fails(hands):
    nodes, el = text_area()
    reader = FakeReader(nodes)
    reader.ax.refuse_set.add("AXSelectedTextRange")
    r = Executor(reader, AllowAll()).run(parse_line('select_text "palabra"'), snap(el), "es")
    assert r.status == FAILED and "does not let" in r.detail


def test_a_selection_that_did_not_take_is_not_reported_as_done(hands):
    nodes, el = text_area()
    reader = FakeReader(nodes)
    real = reader.ax.set_attr

    def set_but_elsewhere(handle, name, value):
        code = real(handle, name, value)
        if name == "AXSelectedTextRange":
            nodes[handle]["AXSelectedText"] = "otra cosa"
        return code

    reader.ax.set_attr = set_but_elsewhere
    r = Executor(reader, AllowAll()).run(parse_line('select_text "palabra"'), snap(el), "es")
    assert r.status == FAILED and "did not take" in r.detail


def test_an_element_without_text_fails(hands):
    nodes = {"b": {"AXRole": "AXButton", "AXTitle": "Archivo", "AXFocused": True}}
    el = Element(id=1, role="AXButton", kind="button", label="Archivo", handle="b", focused=True)
    r = Executor(FakeReader(nodes), AllowAll()).run(parse_line('select_text "Archivo"'), snap(el), "es")
    assert r.status == FAILED and "no text" in r.detail


def test_the_text_that_was_selected_is_not_in_the_result(hands):
    nodes, el = text_area()
    r = Executor(FakeReader(nodes), AllowAll()).run(parse_line('select_text "palabra importante"'), snap(el), "es")
    assert "Primera" not in (r.detail or "")               # the document's text stays where it is


def test_words_typed_a_moment_ago_are_waited_for(hands, monkeypatch):
    nodes, el = text_area()
    nodes["ta"]["AXValue"] = "el informe está"
    reader = FakeReader(nodes)
    reads = {"n": 0}
    real = reader.ax.attr_raw

    def attr_raw(handle, name):
        if name == "AXValue":
            reads["n"] += 1
            if reads["n"] == 3:                            # the rest of the keys have landed
                nodes["ta"]["AXValue"] = "el informe está casi terminado"
        return real(handle, name)

    reader.ax.attr_raw = attr_raw
    monkeypatch.setattr("runtime.executor.TEXT_ARRIVES_S", 5.0)
    r = Executor(reader, AllowAll()).run(parse_line('select_text "casi terminado"'), snap(el), "es")
    assert r.status == DONE and nodes["ta"]["AXSelectedText"] == "casi terminado" and reads["n"] == 3
