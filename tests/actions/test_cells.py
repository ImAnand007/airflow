from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from runtime import controlaction, pointrules, pointwords
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED
from runtime.safety import classify
from runtime.snapshot import Element
from tests.support.keyfakes import Keyboard, LiveReader, button, clipboard, field, snapshot

TABLE = "Producto\tCantidad\nPan\t2\nLeche\t3\n"
FRAME = [100.0, 100.0, 80.0, 20.0]


class Sheet(Keyboard):
    """An executor that records its clicks: the app gives the keyboard to the table, never to the cell."""

    def __init__(self, reader: LiveReader) -> None:
        super().__init__(reader)
        self.clicks: list[tuple[float, float]] = []

    def _point_at(self, *_: object) -> bool:
        return True

    def _pointer_to(self, *_: object) -> bool:
        return True

    def _click(self, x: float, y: float, **options: object) -> bool:
        self.clicks.append((x, y))
        self.reader.ax.focus = "table"
        return True


def cell(identifier: int = 1, **attributes: object) -> Element:
    return Element(identifier, "AXCell", "cell", "B4", handle="b4", frame=list(FRAME), **attributes)


def page_area(identifier: int, label: str = "", **attributes: object) -> Element:
    return Element(identifier, "AXTextArea", "textarea", label, handle=f"area{identifier}", in_web=True, **attributes)


def sheet(focus: object = "table") -> LiveReader:
    reader = LiveReader()
    reader.ax.focus = focus
    reader.ax.says("b4", AXRole="AXCell", AXDescription="B4", AXTitle="B4", AXEnabled=True, AXFocused=False,
                   AXParent="table")
    reader.ax.says("table", AXRole="AXTable", AXEnabled=True)
    return reader


@pytest.fixture(autouse=True)
def hits_what_is_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.hitcheck.still_hits_point", lambda *_: True)


@pytest.mark.parametrize("is_in_page", [False, True])
@pytest.mark.parametrize("text", ["1250", "=SUMA(B2:B3)", TABLE])
def test_a_named_cell_is_clicked_and_takes_the_text(is_in_page: bool, text: str) -> None:
    keys = Sheet(sheet())
    line = parse_line('type #1 "' + text.replace("\n", "\\n").replace("\t", "\\t") + '"')

    result = keys.run(line, snapshot(cell(in_web=is_in_page)), "es")

    assert result.status == DONE, result.detail
    assert keys.typed == [text] and keys.clicks == [(140.0, 110.0)]


@pytest.mark.parametrize("focus", ["b4", "table"])
def test_a_bare_type_goes_to_the_cell_or_the_table_that_has_the_keyboard(focus: str) -> None:
    keys = Sheet(sheet(focus))

    result = keys.run(parse_line('type "1250"'), snapshot(cell(focused=focus == "b4")), "es")

    assert result.status == DONE and keys.typed == ["1250"]


def test_a_table_is_typed_where_the_keyboard_is_in_a_page() -> None:
    keys = Sheet(sheet("b4"))

    result = keys.run(parse_line('type "a\\tb\\nc\\td"'), snapshot(cell(focused=True, in_web=True)), "es")

    assert result.status == DONE, result.detail
    assert keys.typed == ["a\tb\nc\td\n"]


def test_a_drawn_grid_with_no_name_takes_the_text_beside_two_fields() -> None:
    reader = sheet("grid")
    reader.ax.says("grid", AXRole="AXLayoutArea")
    keys = Sheet(reader)

    result = keys.run(parse_line('type "1250"'), snapshot(field(1, "Nombre"), field(2, "Formula", "bar")), "es")

    assert result.status == DONE, result.detail
    assert keys.typed == ["1250"]


def test_the_cell_behind_a_sheet_that_holds_no_field_takes_nothing() -> None:
    keys = Sheet(sheet("b4"))
    covered = replace(snapshot(cell(focused=True)), dialog="sheet", texts=["¿Guardar los cambios?"])

    result = keys.run(parse_line('type "1250"'), covered, "es")

    assert result.status == FAILED and "answer or dismiss it first" in result.detail and keys.typed == []


def test_a_table_on_the_clipboard_is_pasted_into_a_cell() -> None:
    keys = Sheet(sheet())

    with clipboard(TABLE):
        result = keys.run(parse_line("paste #1"), snapshot(cell()), "es")

    assert result.status == DONE and keys.pressed == ["cmd+v"] and keys.clicks


def test_a_named_field_beside_the_cells_is_typed_into_without_a_click() -> None:
    reader = sheet("field")
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXEnabled=True)
    keys = Sheet(reader)

    result = keys.run(parse_line('type #2 "B4"'), snapshot(cell(), field(2)), "es")

    assert result.status == DONE and keys.typed == ["B4"] and keys.clicks == []


@pytest.mark.parametrize(("value", "is_clicked"), [("A1", True), ("Budget", False)])
def test_the_box_with_the_address_of_the_cell_is_clicked_before_it_is_typed_in(value: str, is_clicked: bool) -> None:
    reader = sheet("grid")
    reader.ax.says("field", AXRole="AXTextField", AXTitle="Buscar", AXEnabled=True)

    class Box(Sheet):
        def _click(self, x: float, y: float, **options: object) -> bool:
            super()._click(x, y, **options)
            reader.ax.focus = "field"
            return True

    keys = Box(reader)
    box = field(2, value=value, frame=[10.0, 10.0, 60.0, 20.0])
    reader.ax.set_attr = lambda handle, name, on: setattr(reader.ax, "focus", handle) or 0

    result = keys.run(parse_line('type #2 "B5"'), snapshot(box), "es")

    assert result.status == DONE, result.detail
    assert keys.typed == ["B5"] and bool(keys.clicks) is is_clicked


def test_a_button_of_an_app_takes_no_text_and_one_of_a_page_that_reads_keys_does() -> None:
    reader = LiveReader()
    reader.ax.focus = "play"
    reader.ax.says("play", AXRole="AXButton", AXTitle="Play")
    keys = Keyboard(reader)

    in_app = keys.run(parse_line('type "a"'), snapshot(button(1, "Play", "play")), "en")
    in_page = keys.run(parse_line('type "a"'), snapshot(button(1, "Play", "play", in_web=True)), "en")

    assert in_app.status == FAILED and in_page.status == DONE and keys.typed == ["a"]


def test_the_strict_setting_keeps_text_out_of_a_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    keys = Sheet(sheet())

    result = keys.run(parse_line('type #1 "1250"'), snapshot(cell()), "es")

    assert result.status == FAILED and keys.typed == []


@pytest.mark.parametrize(("name", "is_runnable", "opened"),
                         [("ventas.xlsx", False, True), ("script.command", True, False)])
def test_a_document_is_opened_and_a_file_that_runs_is_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str,
                                                          is_runnable: bool, opened: bool) -> None:
    path = tmp_path / name
    path.write_text("x")
    path.chmod(0o755 if is_runnable else 0o644)
    calls: list[list[str]] = []
    monkeypatch.setattr("runtime.executor.subprocess.run",
                        lambda argv, **_: calls.append(argv) or type("Ran", (), {"returncode": 0, "stderr": ""})())
    monkeypatch.setattr("runtime.executor.apps.default_for_path", lambda _: None)

    result = Keyboard(LiveReader()).run(parse_line(f'open_path "{path}"'), None, "es")

    assert (result.status == DONE) is opened and bool(calls) is opened


@pytest.mark.parametrize(("kind", "is_send"), [("cell", False), ("table", False), ("textfield", True)])
def test_enter_in_a_cell_of_a_page_sends_nothing(kind: str, is_send: bool) -> None:
    grid = Element(1, "AXGroup", kind, "Sheet", handle="grid", focused=True, in_web=True)

    risk = classify(parse_line("key enter"), snapshot(grid))

    assert (risk is not None) is is_send


def test_a_point_two_controls_share_is_judged_by_both_names(monkeypatch: pytest.MonkeyPatch) -> None:
    surface = Element(1, "AXImage", "canvas", "the window", frame=[0.0, 0.0, 400.0, 400.0], seen=True)
    twins = [replace(cell(2), label="Sum", in_web=True), replace(cell(3), label="Delete", in_web=True)]
    line, shown = parse_line("press #1 120 110"), snapshot(surface, *twins)

    def judge() -> pointrules.Judged:
        return pointrules.judge(line, shown, surface, None, read=lambda *_: pointwords.Under(readable=True, inside=True))

    assert not judge().failure and judge().risk.kind == "delete"
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    assert judge().failure


@pytest.mark.parametrize(("label", "button_label", "is_typed"), [
    ("", "Compartir", True), ("Contenido del documento", "Share", True),
    ("Escribe un mensaje", "Adjuntar", False), ("Cuerpo", "Enviar", False)])
def test_lines_are_typed_in_a_document_of_a_page_and_never_where_enter_sends(label: str, button_label: str,
                                                                              is_typed: bool) -> None:
    reader = LiveReader()
    reader.ax.focus = "body"
    reader.ax.says("body", AXRole="AXTextArea", AXTitle=label, AXEnabled=True)
    body = Element(1, "AXTextArea", "textarea", label, handle="body", focused=True, in_web=True)
    keys = Keyboard(reader)

    result = keys.run(parse_line('type "uno\\ndos"'), snapshot(body, button(2, button_label, "b", in_web=True)), "es")

    assert (result.status == DONE) is is_typed, result.detail
    assert keys.typed == (["uno\ndos"] if is_typed else [])


@pytest.mark.parametrize(("address", "label", "target"), [
    ("A4", "", None), ("A4", "Comment", 1), ("Budget", "", 1), ("4:4", "", None)])
def test_a_text_for_the_nameless_area_of_a_sheet_goes_to_its_current_cell(address: str, label: str,
                                                                            target: int | None) -> None:
    area = page_area(1, label, focused=True)
    box = field(2, "", "box", value=address, in_web=True)

    meant = controlaction.as_meant(parse_line('type #1 "150"'), snapshot(area, box))

    assert (meant.target, meant.text) == (target, "150")


@pytest.mark.parametrize("holder", [
    page_area(3, focused=True), page_area(3, value="120", focused=True), page_area(3, "B5", value="7", focused=True),
    cell(3, in_web=True, focused=True)])
def test_a_text_for_the_bar_of_a_sheet_goes_to_the_cell_that_has_the_keyboard(holder: Element) -> None:
    bar, box = page_area(1, value="120\n"), field(2, "", "box", value="B5", in_web=True)

    meant = controlaction.as_meant(parse_line('type #1 "150"'), snapshot(bar, box, holder))

    assert meant.target is None


@pytest.mark.parametrize("code", ["INV1023", "B2", "10:45"])
@pytest.mark.parametrize("holder", [
    None, "code", field(3, "Name", "name", in_web=True, focused=True), button(3, "Attach", "b", in_web=True, focused=True),
    page_area(3, value="Calle 5", focused=True)])
def test_a_text_for_the_nameless_box_of_a_form_stays_in_it(code: str, holder: Element | str | None) -> None:
    box = field(2, "", "code", value=code, in_web=True, focused=holder == "code")
    others = [holder] if isinstance(holder, Element) else []

    meant = controlaction.as_meant(parse_line('type #1 "It did not arrive"'), snapshot(page_area(1), box, *others))

    assert meant.target == 1
