"""What changed between two readings of the screen: synthetic snapshots only, no Mac."""
from dataclasses import replace

from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.treediff import diff, identity, render, worth_it


def element(eid, kind="button", label="", **fields):
    return Element(id=eid, role="AX" + kind.title(), kind=kind, label=label, **fields)


def snap(elements, app=None, window="Notas", texts=None, dialog=""):
    return Snapshot(app=app or {"name": "Notas", "bundle_id": "com.apple.Notes"}, window=window,
                    elements=list(elements), texts=list(texts or []), dialog=dialog)


def change_line(before_element, after_element):
    before, after = snap([before_element]), snap([after_element])
    lines = [line for line in render(diff(before, after), after).splitlines() if line.startswith("~ ")]
    return lines[0]


def test_identity_is_what_makes_an_element_the_same_thing():
    assert identity(element(1, "button", "Guardar", region="main", in_web=True)) == ("button", "Guardar", "main", True)
    assert identity(element(9, "button", "Guardar", region="main", in_web=True)) == ("button", "Guardar", "main", True)


def test_an_unchanged_screen_says_nothing_changed():
    before = snap([element(1, "button", "Guardar")])
    after = snap([element(1, "button", "Guardar")])

    d = diff(before, after)

    assert not d.added and not d.removed and not d.changed and not d.renumbered
    assert render(d, after) == "Nothing changed on the screen since the last step."


def test_an_added_element_keeps_its_id_and_a_removed_one_does_not():
    before = snap([element(1, "button", "Nuevo documento")])
    after = snap([element(1, "button", "Guardar")])

    text = render(diff(before, after), after)

    assert '+ #1 button "Guardar"' in text
    assert '- button "Nuevo documento"' in text
    assert "\n- #" not in text


def test_a_button_that_became_disabled_says_it_was_enabled():
    line = change_line(element(1, "button", "Guardar"), element(1, "button", "Guardar", enabled=False))

    assert line == '~ #1 button "Guardar" disabled            (was: enabled)'


def test_a_field_that_gained_focus_says_it_was_not_focused():
    line = change_line(element(1, "searchfield", "Buscar"), element(1, "searchfield", "Buscar", focused=True))

    assert line == '~ #1 searchfield "Buscar" focused            (was: not focused)'


def test_a_checkbox_that_was_checked_says_it_was_not_checked():
    line = change_line(element(3, "checkbox", "negrita"), element(3, "checkbox", "negrita", marked=True))

    assert line == '~ #3 checkbox "negrita" checked            (was: not checked)'


def test_a_row_that_became_selected_says_it_was_not_selected():
    line = change_line(element(1, "row", "Item"), element(1, "row", "Item", selected=True))

    assert line == '~ #1 row "Item" selected            (was: not selected)'


def test_a_field_whose_value_changed_shows_the_old_value():
    line = change_line(element(1, "textfield", "Nombre", value="hola.txt"),
                       element(1, "textfield", "Nombre", value="chau.txt"))

    assert line == '~ #1 textfield "Nombre" = "chau.txt"            (was: = "hola.txt")'


def test_an_element_that_left_the_view_says_it_was_on_screen():
    line = change_line(element(1, "link", "Más"), element(1, "link", "Más", offscreen=True))

    assert line == '~ #1 link "Más"            (was: on screen)'


def test_duplicate_elements_are_matched_in_order_and_the_surplus_is_reported():
    before = snap([element(1, "button", "Agregar"), element(2, "button", "Agregar"),
                   element(3, "button", "Agregar")])
    after = snap([element(1, "button", "Agregar"), element(2, "button", "Agregar")])

    d = diff(before, after)

    assert [e.id for e in d.removed] == [3]
    assert not d.added and not d.changed and not d.renumbered


def test_a_duplicate_that_changed_is_the_one_matched_in_order():
    before = snap([element(1, "button", "Agregar"), element(2, "button", "Agregar", enabled=False)])
    after = snap([element(1, "button", "Agregar"), element(2, "button", "Agregar")])

    d = diff(before, after)

    assert len(d.changed) == 1
    assert d.changed[0][0].enabled is False and d.changed[0][1].enabled is True


def test_an_element_inserted_at_the_top_renumbers_the_rest_without_renaming_them():
    before = snap([element(1, "button", "A"), element(2, "button", "B")])
    after = snap([element(1, "button", "Nuevo"), element(2, "button", "A"), element(3, "button", "B")])

    d = diff(before, after)
    text = render(d, after)

    assert [e.label for e in d.added] == ["Nuevo"]
    assert not d.removed and not d.changed
    assert d.renumbered
    assert "renumbered" in text
    assert '#2 button "A"' in text and '#3 button "B"' in text
    assert text.splitlines()[-1] == '#3 button "B"'


def test_a_swap_that_only_moves_ids_is_not_reported_as_nothing_changed():
    before = snap([element(1, "button", "A"), element(2, "button", "B")])
    after = snap([element(1, "button", "B"), element(2, "button", "A")])

    d = diff(before, after)
    text = render(d, after)

    assert d.renumbered and not d.added and not d.removed and not d.changed
    assert "Nothing changed" not in text
    assert text.startswith("Since the last step, in the same window:")
    assert "renumbered" in text


def test_a_dialog_that_opened_is_announced():
    before = snap([element(1, "button", "A")])
    after = snap([element(1, "button", "A")], dialog="sheet")

    d = diff(before, after)

    assert d.dialog == ("", "sheet")
    assert "A dialog opened." in render(d, after)


def test_a_dialog_that_closed_is_announced():
    before = snap([element(1, "button", "A")], dialog="sheet")
    after = snap([element(1, "button", "A")])

    d = diff(before, after)

    assert d.dialog == ("sheet", "")
    assert "The dialog closed." in render(d, after)


def test_a_different_window_or_app_sends_the_whole_screen():
    before = snap([element(1, "button", "A")], window="Notas")
    after_window = snap([element(1, "button", "A")], window="Otra")
    after_app = snap([element(1, "button", "A")], app={"name": "Safari", "bundle_id": "com.apple.Safari"})

    d_window = diff(before, after_window)
    d_app = diff(before, after_app)

    assert not d_window.same_place and render(d_window, after_window) == ""
    assert not d_app.same_place and render(d_app, after_app) == ""


def test_a_page_that_changed_its_own_title_sends_the_difference_and_the_new_title() -> None:
    page = Binding("window", (0,), "page", "https://example.org/")
    before = replace(snap([element(1, "button", "A")], window="Inbox"), binding=page)
    after = replace(before, window="(1) Inbox")

    change = diff(before, after)

    assert change.same_place and 'The window title is now: "(1) Inbox"' in render(change, after)


def test_the_same_app_is_recognised_by_bundle_id_or_by_name():
    before = snap([element(1, "button", "A")], app={"name": "Notas"})
    after = snap([element(1, "button", "A")], app={"name": "Notas"})

    assert diff(before, after).same_place


def test_texts_that_arrived_and_left_are_listed():
    before = snap([element(1, "button", "A")], texts=["Sin título"])
    after = snap([element(1, "button", "A")], texts=["Ubicación:", "Sin título"])

    d = diff(before, after)

    assert d.texts_added == ["Ubicación:"] and not d.texts_removed
    assert 'texts: + "Ubicación:"' in render(d, after)


def test_a_text_that_left_and_one_that_arrived_are_both_listed():
    before = snap([element(1, "button", "A")], texts=["Viejo"])
    after = snap([element(1, "button", "A")], texts=["Nuevo"])

    d = diff(before, after)
    line = [one for one in render(d, after).splitlines() if one.startswith("texts:")][0]

    assert d.texts_added == ["Nuevo"] and d.texts_removed == ["Viejo"]
    assert line == 'texts: + "Nuevo" | - "Viejo"'


def test_too_many_change_lines_sends_the_whole_screen():
    before = snap([element(i, "button", f"b{i}") for i in range(1, 6)])
    after = snap([element(i, "button", f"c{i}") for i in range(1, 6)])

    d = diff(before, after)

    assert len(d.added) + len(d.removed) == 10
    assert render(d, after, max_lines=9) == ""
    assert render(d, after, max_lines=10) != ""


def test_worth_it_when_a_large_screen_changes_little():
    before = snap([element(i, "button", f"b{i}") for i in range(1, 61)])
    after_elements = [element(i, "button", f"b{i}") for i in range(1, 61)]
    after_elements[0].enabled = False
    after = snap(after_elements)

    d = diff(before, after)
    rendered = render(d, after)

    assert worth_it(d, after)
    assert len(rendered) <= 0.6 * len(after.serialize(values=True))


def test_worth_it_is_false_when_the_screen_is_entirely_different():
    before = snap([element(i, "button", f"b{i}") for i in range(1, 21)])
    after = snap([element(i, "button", f"c{i}") for i in range(1, 21)])

    d = diff(before, after)

    assert not worth_it(d, after)


def test_a_menu_item_that_changed_is_compared_like_any_element():
    before = snap([element(1, "menu", "Ver > Negrita", marked=False)])
    after = snap([element(1, "menu", "Ver > Negrita", marked=True)])

    d = diff(before, after)

    assert len(d.changed) == 1
    assert "checked" in render(d, after)


def test_menu_items_are_never_in_the_renumbered_list():
    before = snap([element(1, "button", "A"), element(2, "menu", "Archivo > Guardar", shortcut="cmd+s")])
    after = snap([element(1, "button", "Nuevo"), element(2, "button", "A"),
                  element(3, "menu", "Archivo > Guardar", shortcut="cmd+s")])

    text = render(diff(before, after), after)
    listed = [line for line in text.splitlines() if line.startswith("#")]

    assert listed and all("menu" not in line for line in listed)
    assert any("Nuevo" in line for line in listed)
