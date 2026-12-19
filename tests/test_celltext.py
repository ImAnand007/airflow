from runtime import celltext, pagetext


def node(role="AXGroup", **attributes):
    return {"role": role, **attributes}


def window(*children, **attributes):
    return node("AXWindow", children=list(children), **attributes)


def row(*children, **attributes):
    return node("AXRow", children=list(children), **attributes)


def cell(*children, **attributes):
    return node("AXCell", children=list(children), **attributes)


def test_a_row_reads_cells_that_only_hold_descendant_static_text():
    table = row(cell(node("AXStaticText", value="a")), cell(node("AXStaticText", value="b")))
    assert pagetext.text_of(window(table)) == "a | b"


def test_row_cells_keep_their_order_when_direct_and_nested_text_mix():
    table = row(
        cell(value="uno"),
        cell(node("AXStaticText", value="dos")),
        cell(title="tres"),
    )
    assert celltext.row_text(table) == "uno | dos | tres"


def test_a_cell_uses_its_value_before_its_title_and_children():
    table = row(
        cell(node("AXStaticText", value="hijo"), value="valor", title="título"),
        cell(node("AXStaticText", value="hijo"), title="título"),
    )
    assert celltext.row_text(table) == "valor | título"


def test_a_row_without_cell_text_falls_back_to_its_title():
    assert celltext.row_text(row(cell(value="  "), title="Fila")) == "Fila"


def test_unread_rows_cells_and_text_are_omitted():
    table = row(
        cell(unread=True, value="no"),
        cell(node("AXStaticText", unread=True, value="tampoco"), node("AXStaticText", value="sí")),
    )
    assert celltext.row_text(table) == "sí"
    assert celltext.row_text(row(cell(value="x"), unread=True)) == ""


def test_hidden_rows_cells_and_text_are_omitted():
    table = row(
        cell(offscreen=True, value="fuera"),
        cell(
            node("AXStaticText", hidden=True, value="oculto"),
            node("AXStaticText", offscreen=True, value="lejos"),
            node("AXStaticText", value="visible"),
        ),
    )
    assert celltext.row_text(table) == "visible"
    assert celltext.row_text(row(cell(value="x"), hidden=True)) == ""


def test_editable_secure_and_password_controls_never_reveal_values():
    table = row(cell(
        node("AXTextField", value="escrito"),
        node("AXTextArea", value="borrador"),
        node("AXSecureTextField", value="secreto"),
        node("AXPasswordField", value="clave"),
        node("AXTextField", subrole="AXSecureTextField", value="contraseña",
             children=[node("AXStaticText", value="fuga")]),
        node("AXStaticText", value="público"),
    ))
    assert celltext.row_text(table) == "público"


def test_a_nested_row_does_not_add_its_cells_or_text():
    nested = row(cell(value="anidado"))
    table = row(
        cell(value="uno"),
        nested,
        cell(nested, node("AXStaticText", value="dos")),
    )
    assert celltext.row_text(table) == "uno | dos"


def test_repeated_child_text_is_kept_once_within_a_cell():
    table = row(
        cell(node("AXStaticText", value="A"), value="A"),
        cell(node("AXStaticText", value="B"), title="B"),
        cell(
            node("AXStaticText", value="C"),
            node("AXGroup", children=[node("AXStaticText", value="C")]),
        ),
    )
    assert celltext.row_text(table) == "A | B | C"


def test_malformed_nodes_and_children_are_ignored():
    table = row(
        None,
        "texto",
        node("AXCell", value=7, title=["malo"], children="no es una lista"),
        cell(None, {"role": ["malo"]}, node("AXStaticText", value=["no"]), node("AXStaticText", value="ok")),
    )
    assert celltext.row_text(table) == "ok"
    assert celltext.row_text(None) == ""
    assert celltext.row_text({"role": "AXRow", "children": 5}) == ""
    assert celltext.cell_text(None) == ""


def test_unrelated_web_content_inside_a_cell_is_not_read():
    table = row(cell(
        node("AXWebArea", children=[node("AXStaticText", value="ajeno")]),
        node("AXStaticText", value="propio"),
    ))
    assert celltext.row_text(table) == "propio"


def test_descendant_traversal_is_bounded_and_handles_cycles():
    deep = node("AXStaticText", value="demasiado profundo")
    for _ in range(celltext.MAX_DEPTH + 2):
        deep = node("AXGroup", children=[deep])
    table = row(cell(deep))
    assert celltext.row_text(table) == ""

    loop = cell()
    loop["children"] = [loop]
    assert celltext.cell_text(loop) == ""


def test_headings_handle_numeric_text_and_malformed_levels():
    page = window(
        node("AXHeading", title="A", value=3),
        node("AXHeading", title="B", value=" 2 "),
        node("AXHeading", title="C", value="nivel"),
        node("AXHeading", title="D", value=True),
    )
    assert pagetext.text_of(page) == "## A\n## B\n# C\n# D"


def test_headings_can_come_from_subrole_description_or_nested_text():
    page = window(
        node("AXGroup", subrole="AXHeading", title="Sub", children=[node("AXStaticText", value="ignorado")]),
        node("AXGroup", description="Section Heading", title="Desc"),
        node("AXHeading", description="Solo descripción"),
        node("AXHeading", children=[node("AXStaticText", value="Texto hijo")]),
    )
    assert pagetext.text_of(page) == "# Sub\n# Desc\n# Solo descripción\nTexto hijo"
