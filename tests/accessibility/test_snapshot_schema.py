from runtime import axtree, snapshot


def test_axtree_keeps_the_snapshot_schema_import_paths() -> None:
    assert axtree.Element is snapshot.Element
    assert axtree.Snapshot is snapshot.Snapshot
    assert axtree.quote_field is snapshot.quote_field


def test_snapshot_schema_serializes_without_platform_state() -> None:
    element = snapshot.Element(1, "AXButton", "button", "Save")
    screen = snapshot.Snapshot(app={"name": "Notes"}, elements=[element])

    assert screen.get(1) is element
    assert screen.serialize() == 'app "Notes"\n#1 button "Save"'
