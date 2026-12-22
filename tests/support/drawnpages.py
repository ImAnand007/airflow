from __future__ import annotations

from runtime.snapshot import Element, Snapshot

UNDO = Element(1, "AXButton", "button", "Deshacer (⌘Z)", in_web=True, handle="undo")
REDO = Element(2, "AXButton", "button", "Rehacer (⌘Y)", enabled=False, in_web=True, handle="redo")
KEYS_ONLY = Element(7, "AXTextArea", "textarea", "Document content", value="\u200b\u200b", focused=True, in_web=True,
                    handle="keys")
PICTURE = Element(9, "AXWindow", "canvas", "the whole window 900 wide 600 high")


def page(*elements: Element) -> Snapshot:
    """A page of a browser that shows these elements."""
    return Snapshot(app={"name": "Browser", "pid": 3}, window="Letter", elements=list(elements))


def drawn_document(*others: Element) -> Snapshot:
    """A page whose document is only drawn, with its own undo and redo around it."""
    return page(UNDO, REDO, KEYS_ONLY, *others)


def drawn_sheet(address: str, *others: Element) -> Snapshot:
    """A page whose sheet is only drawn: a box says which cells are selected, and what holds the keys has no name."""
    cells = Element(3, "AXImage", "canvas", "drawing surface 1500 wide 589 high", in_web=True, handle="cells")
    box = Element(4, "AXTextField", "textfield", "", value=address, in_web=True, handle="box")
    formula = Element(5, "AXTextArea", "textarea", "", value="Product", in_web=True, handle="formula")
    keys = Element(6, "AXTextArea", "textarea", "", focused=True, in_web=True, handle="keys")

    return page(UNDO, REDO, cells, box, formula, keys, *others)
