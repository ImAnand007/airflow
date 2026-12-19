"""The page's text from a tree dict written by hand, and the reader that gets it from the app.

No window, no screen: `text_of`, `find` and the assembly are pure, and `read` and `selected`
go through fake readers.
"""
from runtime import pagetext


def node(role="AXGroup", **kw):
    d = {"role": role}
    d.update(kw)
    return d


def window(*children, **kw):
    return node("AXWindow", children=list(children), **kw)


# --------------------------------------------------------------------------- reading order
def test_headings_carry_their_level():
    t = window(node("AXHeading", title="Título"), node("AXHeading", title="Sección", value="2"))
    assert pagetext.text_of(t) == "# Título\n## Sección"


def test_a_heading_can_be_named_by_its_subrole_or_description():
    t = window(node("AXGroup", subrole="AXHeading", title="Hola"), node("AXGroup", description="heading", title="Chau"))
    assert pagetext.text_of(t) == "# Hola\n# Chau"


def test_consecutive_static_texts_of_one_parent_are_one_paragraph():
    t = window(
        node("AXGroup", children=[node("AXStaticText", value="Hola"), node("AXStaticText", value="mundo")]),
        node("AXGroup", children=[node("AXStaticText", value="Otra"), node("AXStaticText", value="cosa")]),
    )
    assert pagetext.text_of(t) == "Hola mundo\nOtra cosa"


def test_a_static_text_falls_back_to_its_title():
    t = window(node("AXStaticText", title="Sólo título"))
    assert pagetext.text_of(t) == "Sólo título"


def test_a_link_is_inline_in_its_paragraph():
    t = window(node("AXGroup", children=[
        node("AXStaticText", value="Ver"), node("AXLink", title="aquí"), node("AXStaticText", value="más"),
    ]))
    assert pagetext.text_of(t) == "Ver [aquí] más"


def test_list_items_start_with_a_dash():
    t = window(node("AXList", children=[
        node("AXGroup", children=[node("AXStaticText", value="uno")]),
        node("AXGroup", children=[node("AXStaticText", value="dos")]),
    ]))
    assert pagetext.text_of(t) == "- uno\n- dos"


def test_an_axlistitem_is_a_list_item_too():
    t = window(node("AXList", children=[node("AXListItem", title="tres")]))
    assert pagetext.text_of(t) == "- tres"


def test_a_table_row_joins_its_cells():
    row = node("AXRow", children=[node("AXCell", value="a"), node("AXCell", value="b")])
    t = window(node("AXTable", children=[row]))
    assert pagetext.text_of(t) == "a | b"


def test_an_image_is_named_only_when_it_has_a_description():
    t = window(node("AXImage", description="un gato"), node("AXImage"))
    assert pagetext.text_of(t) == "(image: un gato)"


def test_controls_are_not_page_text():
    t = window(node("AXStaticText", value="Contenido"), node("AXButton", title="Guardar"),
               node("AXTextField", value="lo que el usuario escribió"))
    assert pagetext.text_of(t) == "Contenido"


def test_a_page_with_nothing_but_controls_falls_back_to_their_labels():
    t = window(node("AXButton", title="Guardar"), node("AXButton", title="Cancelar"))
    assert pagetext.text_of(t) == "Guardar\nCancelar"


# ------------------------------------------------------------------- what part of the window
def web_and_native():
    chrome = node("AXGroup", children=[node("AXStaticText", value="barra")])
    page = node("AXWebArea", in_web=True, children=[node("AXStaticText", value="página", in_web=True)])
    return window(chrome, page)


def test_a_page_is_only_what_is_inside_its_web_area():
    assert pagetext.text_of(web_and_native()) == "página"


def test_web_only_false_reads_the_chrome_too():
    assert pagetext.text_of(web_and_native(), web_only=False) == "barra\npágina"


def test_a_native_window_with_no_web_area_is_read_whole():
    native = window(node("AXGroup", children=[node("AXStaticText", value="barra")]),
                    node("AXStaticText", value="texto"))
    assert pagetext.text_of(native) == "barra\ntexto"


def test_with_a_main_landmark_the_menus_and_footer_are_left_out():
    t = window(
        node("AXGroup", subrole="AXLandmarkNavigation", children=[node("AXStaticText", value="menú")]),
        node("AXGroup", subrole="AXLandmarkMain", children=[node("AXStaticText", value="contenido")]),
        node("AXGroup", subrole="AXLandmarkContentInfo", children=[node("AXStaticText", value="pie")]),
        node("AXGroup", subrole="AXLandmarkBanner", children=[node("AXStaticText", value="logo")]),
    )
    assert pagetext.text_of(t) == "contenido"


def test_without_a_main_landmark_everything_is_read():
    t = window(node("AXGroup", subrole="AXLandmarkNavigation", children=[node("AXStaticText", value="menú")]))
    assert pagetext.text_of(t) == "menú"


def test_text_repeated_right_after_itself_is_written_once():
    t = window(node("AXGroup", children=[node("AXStaticText", value="Igual"), node("AXStaticText", value="Igual")]))
    assert pagetext.text_of(t) == "Igual"


def test_text_stops_at_a_paragraph_boundary_with_a_marker():
    vals = [f"p{i}" * 15 for i in range(5)]
    paras = [node("AXGroup", children=[node("AXStaticText", value=v)]) for v in vals]
    text = pagetext.text_of(window(*paras), max_chars=70)
    assert text.endswith("[... more below]")
    body = text[: -len("[... more below]")].strip().splitlines()
    assert body == vals[:2]                           # stopped before the third paragraph


def test_no_marker_when_everything_fits():
    t = window(node("AXGroup", children=[node("AXStaticText", value="corto")]))
    assert pagetext.text_of(t, max_chars=100) == "corto"


# ------------------------------------------------------------------------------- the reader
class Reader:
    """A fake front app: what the walk would have found, hand-made."""

    def __init__(self, info=None, raise_on_window=False, bundle="com.example.Notes", app=None):
        self.info = info
        self.raise_on_window = raise_on_window
        self.bundle = bundle
        self._app = app
        self.ax = None

    def front(self):
        if self._app is not None:
            return self._app
        return {"pid": 7, "name": "Notes", "bundle_id": self.bundle}

    def window(self, pid, limits):
        if self.raise_on_window:
            raise RuntimeError("no window")
        return self.info, {}


def test_read_returns_the_front_apps_text():
    info = {"title": "Notas", "tree": window(node("AXStaticText", value="Hola mundo")), "focused": None}
    got = pagetext.read(Reader(info))
    assert got["title"] == "Notas" and got["text"] == "Hola mundo"
    assert got["chars"] == 10 and got["truncated"] is False and got["url"] is None
    assert isinstance(got["ms"], float)


def test_read_keeps_the_first_paragraph_whole_under_the_limit():
    info = {"title": "", "tree": window(node("AXGroup", children=[node("AXStaticText", value="p" * 40)]),), "focused": None}
    got = pagetext.read(Reader(info), max_chars=10)
    assert got["truncated"] is False                    # the first paragraph is always kept whole
    assert got["chars"] == 40


def test_read_never_raises():
    got = pagetext.read(Reader(None, raise_on_window=True))
    assert got == {"title": "", "url": None, "text": "", "chars": 0, "truncated": False, "ms": got["ms"]}


def test_read_with_no_front_app_is_empty():
    r = Reader(None)
    r._app = {}
    got = pagetext.read(r)
    assert got["text"] == "" and got["title"] == ""


def test_read_includes_the_url_when_it_can_be_known(monkeypatch):
    from runtime import context
    monkeypatch.setattr(context, "front_url", lambda reader: "https://example.com")
    info = {"title": "", "tree": window(node("AXStaticText", value="x")), "focused": None}
    assert pagetext.read(Reader(info))["url"] == "https://example.com"


# ----------------------------------------------------------------------------- the selection
class FakeAX:
    def __init__(self, focused="FOCUS", selected="hola", boom=False):
        self.focused, self.selected, self.boom = focused, selected, boom

    def app_element(self, pid):
        if self.boom:
            raise RuntimeError("no access")
        return "APP"

    def attr_raw(self, el, name):
        return self.focused if name == "AXFocusedUIElement" else None

    def attr(self, el, name):
        return self.selected if name == "AXSelectedText" else None


def test_selected_returns_the_focused_text():
    r = Reader(None)
    r.ax = FakeAX(selected="lo elegido")
    assert pagetext.selected(r) == "lo elegido"


def test_selected_is_empty_without_a_selection_or_on_error():
    r = Reader(None)
    r.ax = FakeAX(focused=None)
    assert pagetext.selected(r) == ""
    r.ax = FakeAX(boom=True)
    assert pagetext.selected(r) == ""
    r._app = {}
    r.ax = FakeAX()
    assert pagetext.selected(r) == ""


# ------------------------------------------------------------------------- a slice for a quote
def test_find_returns_the_slice_around_the_needle():
    text = "x" * 100 + " El gato duerme " + "y" * 100
    got = pagetext.find(text, "gato", around=10)
    assert "El gato duerme" in got and len(got) < len(text)


def test_find_ignores_accents_and_case():
    assert "sección" in pagetext.find("La sección de ayuda", "SECCION")


def test_find_matches_several_words_in_order_across_punctuation():
    text = "antes política,\nprivacidad después"
    assert "política" in pagetext.find(text, "politica privacidad")


def test_find_returns_empty_when_the_words_are_not_there():
    assert pagetext.find("hola mundo", "gato") == ""
    assert pagetext.find("hola", "") == ""
    assert pagetext.find("", "gato") == ""
