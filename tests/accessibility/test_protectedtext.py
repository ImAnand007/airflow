import pytest

from runtime import axtree, pagetext


def _protected(child: dict) -> dict:
    return {"role": "AXTextField", "subrole": "AXSecureTextField", "title": "Field", "children": [child]}


def test_protected_children_are_neither_window_text_nor_row_labels() -> None:
    field = _protected({"role": "AXStaticText", "value": "Hidden"})
    row = {"role": "AXRow", "children": [field, {"role": "AXStaticText", "value": "Public"}]}

    window = axtree._window_read(row, 10)

    assert window.static.labels == ["Public"]
    assert [element.label for element in window.elements if element.kind == "row"] == ["Public"]
    assert any(element.secure for element in window.elements)


@pytest.mark.parametrize("attribute", [{"subrole": "AXSecureTextField"}, {"secure": True}])
def test_a_protected_static_label_cannot_become_a_reading(attribute: dict) -> None:
    label = {"role": "AXStaticText", "value": "Hidden", **attribute}

    assert not axtree._window_read(label, 10).static.labels
    assert not pagetext.text_of(label)


def test_the_label_fallback_cannot_reveal_protected_descendants() -> None:
    field = _protected({"role": "AXStaticText", "title": "Hidden"})

    assert "Hidden" not in pagetext.text_of(field)
