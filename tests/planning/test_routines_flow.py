from runtime.routines import record, replay, request, store
from runtime.routines.schema import RoutineStep
from runtime.snapshot import Element, Snapshot

SEARCH = Element(1, "AXSearchField", "searchfield", "Buscar")


def test_a_saved_task_replays_from_its_name(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_ROUTINES", str(tmp_path / "routines.json"))
    name = request.save_request("Che, guardá esto como comprar café", "es")
    assert name == "comprar cafe"

    facts = record.Finished(request="buscá café en la tienda", lang="es", app="com.example.shop",
                            place="com.example.shop",
                            actions=(record.SessionAction("press #1", "done"),
                                     record.SessionAction('type #1 "café"', "done")),
                            elements=(SEARCH,))
    routine = record.build(name, facts)
    assert routine is not None
    store.RoutineStore().put(routine)

    run_name = request.run_request("ejecutá comprar café", "es")
    saved = store.RoutineStore().get(run_name)
    assert saved is not None and saved.steps == (RoutineStep("press", "searchfield", "Buscar"),
                                                 RoutineStep("type", ordinal=2,
                                                             target_role="searchfield",
                                                             target_label="Buscar"))

    screen = Snapshot(app={"name": "Shop", "bundle_id": "com.example.shop"},
                      elements=[Element(9, "AXSearchField", "searchfield", "Buscar")])
    result = replay.replay(saved, screen)

    assert result.lines == ("press #9", 'type #9 "cafe"')
    assert result.handed_back is False
