from __future__ import annotations

import pytest

from runtime.axtree import Element, Snapshot
from runtime.noteproof import NoteProof

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 41}


class FakeAccessibility:
    def __init__(self, value: str = "", selected: str = "", selection_range: object = (0, 0),
                 missing: frozenset[str] = frozenset()) -> None:
        self.nodes = {"editor": {"AXValue": value, "AXSelectedText": selected}}
        if selection_range is not None:
            self.nodes["editor"]["AXSelectedTextRange"] = selection_range
        self.missing = set(missing)
        self.broken = False

    def attr_raw(self, handle: object, name: str) -> object:
        if self.broken:
            raise RuntimeError("no access")
        if handle != "editor" or name in self.missing:
            return None

        return self.nodes["editor"].get(name)

    def type_at_caret(self, text: str, *, trailing: str = "") -> None:
        node = self.nodes["editor"]
        value = node["AXValue"]
        location, _ = node.get("AXSelectedTextRange", (len(value.encode("utf-16-le")) // 2, 0))
        units = value.encode("utf-16-le")
        at = len(units[:location * 2].decode("utf-16-le"))
        node["AXValue"] = value[:at] + text + value[at:] + trailing


class Reader:
    def __init__(self, ax: object) -> None:
        self.ax = ax


def editor(**fields: object) -> Element:
    element = Element(id=1, role="AXTextArea", kind="textarea", label="",
                      focused=True, enabled=True, handle="editor")
    for name, value in fields.items():
        setattr(element, name, value)

    return element


def snapshot(elements: list[Element] | None = None, app: dict | None = None) -> Snapshot:
    chosen = [editor()] if elements is None else elements
    return Snapshot(app=dict(APP if app is None else app), elements=chosen)


def prepared(value: str = "old", text: str = "new",
             selection_range: object = (3, 0)) -> tuple[NoteProof, FakeAccessibility]:
    ax = FakeAccessibility(value=value, selection_range=selection_range)
    proof = NoteProof()
    assert proof.prepare(Reader(ax), snapshot(), text)
    return proof, ax


def test_prepare_accepts_a_single_focused_notes_editor_and_verifies_typed_text() -> None:
    proof, ax = prepared()
    ax.type_at_caret("new")

    assert proof.verifies(Reader(ax), snapshot())


def test_verifies_multiline_text_inserted_at_the_caret_in_the_middle() -> None:
    proof, ax = prepared(value="hello world", text="big\nline", selection_range=(5, 0))
    ax.type_at_caret("big\nline")

    assert proof.verifies(Reader(ax), snapshot())


@pytest.mark.parametrize("wrong_value", [
    "hellpbig\nline world",
    "hello world",
    "hellobig\nline world!",
    "big\nlinehello world",
    "hellobig\nline",
])
def test_verifies_rejects_changed_original_wrong_caret_or_inexact_insertion(wrong_value: str) -> None:
    proof, ax = prepared(value="hello world", text="big\nline", selection_range=(5, 0))
    ax.nodes["editor"]["AXValue"] = wrong_value

    assert not proof.verifies(Reader(ax), snapshot())


def test_prepare_rejects_a_notes_editor_with_nonempty_selection() -> None:
    ax = FakeAccessibility(value="old", selected="old", selection_range=(0, 3))

    assert not NoteProof().prepare(Reader(ax), snapshot(), "new")


@pytest.mark.parametrize("app", [
    {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 41},
    {"name": "Notes", "bundle_id": "com.apple.Notes"},
    {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 0},
])
def test_prepare_rejects_another_app_or_missing_pid(app: dict) -> None:
    ax = FakeAccessibility(value="old", selection_range=(3, 0))

    assert not NoteProof().prepare(Reader(ax), snapshot(app=app), "new")


@pytest.mark.parametrize("elements", [
    [],
    [editor(), editor(id=2, handle="other")],
    [editor(focused=False)],
    [editor(enabled=False)],
    [editor(offscreen=True)],
    [editor(secure=True)],
    [editor(kind="securefield")],
    [editor(subrole="AXSecureTextField")],
    [editor(handle=None)],
])
def test_prepare_requires_a_single_focused_enabled_visible_unprotected_editor(elements: list[Element]) -> None:
    ax = FakeAccessibility(value="old", selection_range=(3, 0))

    assert not NoteProof().prepare(Reader(ax), snapshot(elements), "new")


@pytest.mark.parametrize("case", ["value", "selected", "broken", "reader", "empty_text"])
def test_prepare_fails_closed_on_missing_or_invalid_ax_input(case: str) -> None:
    missing = frozenset({"AXValue"}) if case == "value" else frozenset()
    if case == "selected":
        missing = frozenset({"AXSelectedText", "AXSelectedTextRange"})
    ax = FakeAccessibility(value="old", selection_range=(3, 0), missing=missing)
    if case == "broken":
        ax.broken = True
    reader = object() if case == "reader" else Reader(ax)
    text = "" if case == "empty_text" else "new"

    assert not NoteProof().prepare(reader, snapshot(), text)


def test_prepare_rejects_an_empty_note_replacement_text() -> None:
    ax = FakeAccessibility(value="old", selection_range=(3, 0))

    assert not NoteProof().prepare(Reader(ax), snapshot(), "")


@pytest.mark.parametrize("selection_range", [(0, 2), (99, 0), "bad", (True, 0)])
def test_prepare_rejects_an_invalid_or_nonempty_selection_range(selection_range: object) -> None:
    ax = FakeAccessibility(value="old", selection_range=selection_range)

    assert not NoteProof().prepare(Reader(ax), snapshot(), "new")


def test_prepare_uses_full_raw_value_instead_of_clipped_snapshot_value() -> None:
    original = "A" * 240 + "tail"
    clipped = snapshot([editor(value="A" * 200)])
    ax = FakeAccessibility(value=original, selection_range=(len(original), 0))
    proof = NoteProof()

    assert proof.prepare(Reader(ax), clipped, "new")
    ax.type_at_caret("new")
    assert proof.verifies(Reader(ax), clipped)


def test_verifies_rejects_a_change_after_the_clipped_prefix() -> None:
    original = "A" * 240 + "tail"
    ax = FakeAccessibility(value=original, selection_range=(len(original), 0))
    proof = NoteProof()
    assert proof.prepare(Reader(ax), snapshot([editor(value="A" * 200)]), "new")
    ax.nodes["editor"]["AXValue"] = original[:230] + "Z" + original[231:] + "new"

    assert not proof.verifies(Reader(ax), snapshot([editor(value="A" * 200)]))


def test_verifies_normalizes_line_endings_and_allows_notes_trailing_newline() -> None:
    original = "one\r\ntwo"
    text = "three\r\nfour"
    ax = FakeAccessibility(value=original, selection_range=(len(original), 0))
    proof = NoteProof()
    assert proof.prepare(Reader(ax), snapshot(), text)

    ax.nodes["editor"]["AXValue"] = original + text + "\n"
    assert proof.verifies(Reader(ax), snapshot())
    ax.nodes["editor"]["AXValue"] = (original + text).replace("\r\n", "\n")
    assert proof.verifies(Reader(ax), snapshot())


def test_verifies_reads_the_caret_in_utf16_units() -> None:
    original = "hi 😀!"
    proof, ax = prepared(value=original, text="X", selection_range=(5, 0))
    ax.type_at_caret("X")

    assert proof.verifies(Reader(ax), snapshot())


def test_verifies_requires_the_same_pid_and_focused_editor_handle() -> None:
    proof, ax = prepared()
    ax.type_at_caret("new")

    assert not proof.verifies(Reader(ax), snapshot(app=dict(APP, pid=99)))
    assert not proof.verifies(Reader(ax), snapshot([editor(handle="other")]))
    assert not proof.verifies(Reader(ax), snapshot([editor(focused=False)]))
    assert not proof.verifies(Reader(ax), snapshot([editor(), editor(id=2, handle="second")]))


def test_verifies_fails_closed_when_selection_or_ax_changes() -> None:
    proof, ax = prepared()
    ax.type_at_caret("new")
    assert proof.verifies(Reader(ax), snapshot())

    ax.nodes["editor"]["AXSelectedText"] = "new"
    assert not proof.verifies(Reader(ax), snapshot())
    ax.nodes["editor"]["AXSelectedText"] = ""
    ax.nodes["editor"]["AXSelectedTextRange"] = (0, 1)
    assert not proof.verifies(Reader(ax), snapshot())
    ax.nodes["editor"]["AXSelectedTextRange"] = (3, 0)
    ax.nodes["editor"]["AXValue"] = None
    assert not proof.verifies(Reader(ax), snapshot())
    ax.broken = True
    assert not proof.verifies(Reader(ax), snapshot())


def test_verifies_fails_closed_when_reader_missing_or_after_failed_prepare() -> None:
    proof, ax = prepared()
    ax.type_at_caret("new")
    assert proof.verifies(Reader(ax), snapshot())

    assert not proof.verifies(object(), snapshot())
    assert not proof.prepare(Reader(ax), snapshot(), "")
    assert not proof.verifies(Reader(ax), snapshot())


def test_unknown_caret_only_accepts_an_exact_append() -> None:
    ax = FakeAccessibility(value="ab", selection_range=None)
    proof = NoteProof()
    assert proof.prepare(Reader(ax), snapshot(), "X")

    ax.nodes["editor"]["AXValue"] = "aXb"
    assert not proof.verifies(Reader(ax), snapshot())
    ax.nodes["editor"]["AXValue"] = "abX"
    assert proof.verifies(Reader(ax), snapshot())


def test_instance_state_does_not_expose_plaintext() -> None:
    original = "private original words"
    text = "confidential typed words"
    ax = FakeAccessibility(value=original, selection_range=(len(original), 0))
    proof = NoteProof()
    assert proof.prepare(Reader(ax), snapshot(), text)
    exposed = repr(proof) + repr(vars(proof))

    assert "private original" not in exposed and "confidential typed" not in exposed
    ax.type_at_caret(text)
    assert proof.verifies(Reader(ax), snapshot())


def test_a_collapsed_range_allows_an_attributed_note_and_normalized_accents() -> None:
    class AttributedText:
        def string(self) -> str:
            return "Cena"

    ax = FakeAccessibility(value="Cena", selection_range=(4, 0))
    ax.nodes["editor"]["AXValue"] = AttributedText()
    ax.nodes["editor"]["AXSelectedText"] = None
    proof = NoteProof()

    assert proof.prepare(Reader(ax), snapshot(), " con café")
    ax.nodes["editor"]["AXValue"] = "Cena con cafe\u0301"
    assert proof.verifies(Reader(ax), snapshot())
