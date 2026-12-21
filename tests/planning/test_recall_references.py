from runtime.recall import store
from runtime.recall.context import RecallRequest, recall_note
from runtime.recall.references import attached_references
from runtime.recall.schema import Scope, fact_for, global_scope

GLOBAL = global_scope()


class UntouchedPath:
    def __fspath__(self) -> str:
        raise AssertionError("recall storage must not be read")


def saved(tmp_path, *facts) -> str:
    path = tmp_path / "recall.json"
    store.save(list(facts), str(path))
    return str(path)


def note(path, command: str, scope: Scope = GLOBAL) -> str:
    return recall_note(RecallRequest(command, scope, is_enabled=True, path=path))


def test_an_incidental_english_file_mention_reads_no_storage_and_returns_empty(tmp_path):
    path = saved(tmp_path, fact_for(GLOBAL, "invoice", "paid"))

    assert note(path, "open the saved invoice") == ""
    request = RecallRequest("open the saved invoice", GLOBAL, is_enabled=True, path=UntouchedPath())
    assert recall_note(request) == ""


def test_an_incidental_spanish_file_mention_reads_no_storage_and_returns_empty(tmp_path):
    path = saved(tmp_path, fact_for(GLOBAL, "factura", "pagada"))

    assert note(path, "abrí la factura guardada") == ""
    request = RecallRequest("abrí la factura guardada", GLOBAL, is_enabled=True, path=UntouchedPath())
    assert recall_note(request) == ""


def test_insert_and_type_intent_unlock_generic_markers(tmp_path):
    path = saved(
        tmp_path,
        fact_for(GLOBAL, "project color", "maple"),
        fact_for(GLOBAL, "color de proyecto", "arce"),
    )

    assert "maple" in note(path, "insert my saved project color")
    assert "maple" in note(path, "type my saved project color")
    assert "arce" in note(path, "insertá mi color de proyecto guardado")
    assert "arce" in note(path, "escribí mi color de proyecto guardado")


def test_explicit_memory_mentions_work_without_an_intent(tmp_path):
    path = saved(
        tmp_path,
        fact_for(GLOBAL, "invoice", "paid"),
        fact_for(GLOBAL, "factura", "pagada"),
    )

    assert "paid" in note(path, "open the invoice from memory")
    assert "pagada" in note(path, "abrí la factura de mi memoria")


def test_ambiguous_negations_with_punctuation_withhold_recall(tmp_path):
    path = saved(
        tmp_path,
        fact_for(GLOBAL, "project color", "maple"),
        fact_for(GLOBAL, "color de proyecto", "arce"),
    )

    for command in (
        "no, use my saved project color",
        "use my saved project color, no",
        "no, usá mi color de proyecto guardado",
        "usá mi color de proyecto guardado, no",
    ):
        assert note(path, command) == "", command


def test_generic_markers_after_keys_need_an_intent(tmp_path):
    path = saved(tmp_path, fact_for(GLOBAL, "factura", "pagada"))

    assert note(path, "abrí la factura que guardé") == ""
    assert "pagada" in note(path, "usá la factura que guardé")


def test_a_generic_and_explicit_marker_on_the_same_key_dedupe():
    attached = attached_references("use my saved project color from memory", {"project color"})

    assert [attachment.key for attachment in attached] == ["project color"]
