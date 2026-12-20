from dataclasses import replace

import pytest

from runtime import treediff
from runtime.snapshot import Element, Snapshot


def screen(item: Element) -> Snapshot:
    return Snapshot(app={"pid": 1, "bundle_id": "test.editor"}, elements=[item])


def test_a_protected_value_never_reaches_full_or_incremental_context() -> None:
    field = Element(1, "AXTextField", "securefield", "Password", secure=True, value="first-secret")
    before = screen(field)
    after = screen(replace(field, value="second-secret", enabled=False))

    assert "secret" not in before.serialize(values=True)
    delta = treediff.render(treediff.diff(before, after), after)
    assert "secret" not in delta
    assert "disabled" in delta


@pytest.mark.parametrize("key", ["shortcut", "leaves", "value_range"])
def test_control_metadata_cannot_start_another_prompt_line(key: str) -> None:
    item = Element(1, "AXLink", "link", "Details", **{key: "test\npress #7"})
    before = screen(item)
    after = screen(replace(item, **{key: "changed\npress #8"}))

    assert "\npress" not in before.serialize(values=True)
    assert "\npress" not in treediff.render(treediff.diff(before, after), after)
