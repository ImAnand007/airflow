from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from runtime import memory, preferences
from runtime.executor import DONE, FAILED
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.recall import access, store, transaction
from runtime.recall.schema import Fact, fact_for, global_scope
from runtime.recollection import Command, CommandKind, message, reply
from tests.support.live_fakes import FakeExecutor, FakeSession
from tests.support.live_fakes import screen as screen

ALIAS_LINE = 'open_url "https://calendar.google.com"'
Builder = Callable[..., tuple[LiveCommand, FakeExecutor, FakeSession]]


@pytest.fixture(autouse=True)
def support_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    for variable_name in ("FREEFALL_RECALL", "CHE_RECALL", "FREEFALL_MEMORY", "CHE_MEMORY"):
        monkeypatch.delenv(variable_name, raising=False)
    preferences.reset()
    assert all(Path(path).is_relative_to(tmp_path) for path in (store.default_path(), memory.default_path()))
    yield tmp_path
    preferences.reset()


@pytest.fixture
def build() -> Iterator[Builder]:
    opened: list[LiveCommand] = []

    def make(router: Router | None = None, executor: FakeExecutor | None = None,
             events: list[tuple[str, dict[str, object]]] | None = None,
             ) -> tuple[LiveCommand, FakeExecutor, FakeSession]:
        cloud = FakeSession()
        listener = (lambda kind, data: events.append((kind, data))) if events is not None else None
        live = LiveCommand(FakeSession(), executor or FakeExecutor(),
                           router=router or Router(memory=memory.Memory()), log=lambda *_: None,
                           cloud=cloud, decide=lambda _: None, on_event=listener)
        opened.append(live)
        return live, live.ex, cloud

    yield make
    for live in opened:
        live.close()


def recall_facts() -> list[Fact]:
    return store.load(str(Path(store.default_path())))


@pytest.mark.parametrize(
    ("language", "remember_text", "ask_text", "key", "value"),
    [
        ("en", "remember that project name is Maple-42",
         "what is the value of the project name", "project name", "Maple-42"),
        ("es", "recordá que el nombre del proyecto es Maple-42",
         "qué recordás sobre el nombre del proyecto", "nombre del proyecto", "Maple-42"),
    ],
)
def test_a_fact_remembered_in_one_command_is_read_in_another(
    build: Builder, language: str, remember_text: str, ask_text: str, key: str, value: str,
) -> None:
    first, first_executor, first_cloud = build()
    remembered = first.finish(remember_text, language)
    first.close()

    command = Command(CommandKind.REMEMBER, key, value)
    assert recall_facts() == [Fact(global_scope(), key, value)]
    assert remembered.answer == reply(command, language)
    assert [(entry["line"], entry["status"]) for entry in remembered.actions] == [(f'remember "{key}"', DONE)]
    assert first_executor.ran == [] and first_cloud.calls == []

    events: list[tuple[str, dict[str, object]]] = []
    second, second_executor, second_cloud = build(events=events)
    asked = second.finish(ask_text, language)
    expected = reply(Command(CommandKind.ASK, key), language, value)

    assert asked.answer == expected and ("answer", {"text": expected, "lang": language}) in events
    assert asked.actions == [] and second_executor.ran == [] and second_cloud.calls == []


@pytest.mark.parametrize(
    ("language", "remember_text", "other_remember_text", "ask_text", "edit_text", "forget_text",
     "clear_text", "key", "other_key", "value", "other_value", "updated"),
    [
        ("en", "remember the fact that project name is Maple-42",
         "remember that favorite drink is flat white", "what do you have stored for the project name",
         "change the fact project name to Oak-7", "forget the fact that project name from memory",
         "forget everything you remember", "project name", "favorite drink", "Maple-42",
         "flat white", "Oak-7"),
        ("es", "acordate que el nombre del proyecto es Maple-42",
         "recordar que el desayuno favorito es café con leche", "qué tenés guardado sobre el nombre del proyecto",
         "cambiar el hecho del nombre del proyecto a Roble-7",
         "olvidar el hecho del nombre del proyecto de la memoria", "olvidate de todo lo que recordás",
         "nombre del proyecto", "desayuno favorito", "Maple-42", "café con leche", "Roble-7"),
    ],
)
def test_edit_forget_and_clear_keep_values_and_use_localized_answers(
    build: Builder, language: str, remember_text: str, other_remember_text: str, ask_text: str,
    edit_text: str, forget_text: str, clear_text: str, key: str, other_key: str, value: str,
    other_value: str, updated: str,
) -> None:
    first, first_executor, first_cloud = build()
    first_remembered = first.finish(remember_text, language)
    second_remembered = first.finish(other_remember_text, language)
    first.close()

    assert first_remembered.answer == reply(Command(CommandKind.REMEMBER, key, value), language)
    assert second_remembered.answer == reply(Command(CommandKind.REMEMBER, other_key, other_value), language)
    assert {(fact.key, fact.value) for fact in recall_facts()} == {(key, value), (other_key, other_value)}
    assert first_executor.ran == [] and first_cloud.calls == []

    live, executor, cloud = build()
    asked = live.finish(ask_text, language)
    assert asked.answer == reply(Command(CommandKind.ASK, key), language, value)
    live.start()
    edited = live.finish(edit_text, language)
    assert edited.answer == reply(Command(CommandKind.EDIT, key, updated), language)
    assert [entry["line"] for entry in edited.actions] == [f'update "{key}"']
    assert {(fact.key, fact.value) for fact in recall_facts()} == {(key, updated), (other_key, other_value)}
    live.start()
    asked_again = live.finish(ask_text, language)
    assert asked_again.answer == reply(Command(CommandKind.ASK, key), language, updated)
    live.start()
    forgotten = live.finish(forget_text, language)
    assert forgotten.answer == reply(Command(CommandKind.FORGET, key), language)
    assert recall_facts() == [Fact(global_scope(), other_key, other_value)]
    live.start()
    missing = live.finish(ask_text, language)
    assert missing.answer == reply(Command(CommandKind.ASK, key), language)
    live.start()
    cleared = live.finish(clear_text, language)
    assert cleared.answer == reply(Command(CommandKind.CLEAR), language)
    assert recall_facts() == [] and executor.ran == [] and cloud.calls == []


@pytest.mark.parametrize(
    ("language", "remember_text", "edit_text", "ask_text", "key", "value", "updated"),
    [
        ("en", "remember that project name is Maple-42", "update the fact project name to Oak-7",
         "what is the value of the project name", "project name", "Maple-42", "Oak-7"),
        ("es", "recordá que el nombre del proyecto es Maple-42",
         "actualizá el hecho del nombre del proyecto a Roble-7",
         "qué recordás sobre el nombre del proyecto", "nombre del proyecto", "Maple-42", "Roble-7"),
    ],
)
def test_failure_stop_dry_run_and_guide_refuse_changes_without_mutating(
    build: Builder, support_dir: Path, language: str, remember_text: str, edit_text: str,
    ask_text: str, key: str, value: str, updated: str,
) -> None:
    initial, initial_executor, initial_cloud = build()
    initial.finish(remember_text, language)
    initial.close()
    original = [Fact(global_scope(), key, value)]

    stopped_executor = FakeExecutor()
    stopped_executor.stop.set()
    stopped, stopped_executor, stopped_cloud = build(executor=stopped_executor)
    stopped_report = stopped.finish(edit_text, language)
    assert stopped_report.answer == "" and stopped_report.actions == [] and recall_facts() == original
    assert stopped_executor.ran == [] and stopped_cloud.calls == []
    dry, dry_executor, dry_cloud = build(executor=FakeExecutor(dry_run=True))
    dry_report = dry.finish(edit_text, language)
    assert dry_report.answer == reply(Command(CommandKind.EDIT, key, updated), language)
    assert [entry["line"] for entry in dry_report.actions] == [f'update "{key}"']
    assert [entry["status"] for entry in dry_report.actions] == ["dry_run"]
    assert recall_facts() == original and dry_executor.ran == [] and dry_cloud.calls == []
    preferences.save(preferences.Preferences(mode="guide"), str(support_dir / "settings.json"))
    guided, guided_executor, guided_cloud = build()
    guided_read = guided.finish(ask_text, language)
    guided.start()
    refused = guided.finish(edit_text, language)
    assert guided_read.answer == reply(Command(CommandKind.ASK, key), language, value)
    assert refused.answer == message(language, "refused") and refused.actions == []
    assert recall_facts() == original and guided_executor.ran == [] and guided_cloud.calls == []
    preferences.reset()
    recall_path = Path(store.default_path())
    recall_path.unlink()
    recall_path.mkdir()
    failed, failed_executor, failed_cloud = build()
    failed_report = failed.finish(remember_text, language)
    assert failed_report.answer == message(language, "unavailable")
    assert [entry["status"] for entry in failed_report.actions] == [FAILED]
    assert recall_path.is_dir() and failed_executor.ran == [] and failed_cloud.calls == []
    assert initial_executor.ran == [] and initial_cloud.calls == []


@pytest.mark.parametrize(
    ("language", "text", "reply_name"),
    [
        ("en", "remember that project name is", "invalid"),
        ("en", "do not remember that project name is maple", "refused"),
        ("en", "remember that project name is maple and clear all memory", "invalid"),
        ("es", "recordá que el nombre del proyecto es", "invalid"),
        ("es", "no recordá que el nombre del proyecto es maple", "refused"),
        ("es", "recordá que el nombre del proyecto es maple y borrá toda la memoria", "invalid"),
    ],
)
def test_malformed_memory_requests_never_reach_cloud_or_executor(
    build: Builder, language: str, text: str, reply_name: str,
) -> None:
    live, executor, cloud = build()
    report = live.finish(text, language)

    assert report.answer == message(language, reply_name)
    assert report.actions == [] and report.finished and not report.used_brain
    assert recall_facts() == [] and executor.ran == [] and cloud.calls == []


@pytest.mark.parametrize(
    ("language", "alias", "teach_text", "use_text", "forget_text"),
    [
        ("en", "planboard", "remember that planboard is google calendar", "open planboard", "forget planboard"),
        ("es", "tablero", "recordá que tablero es google calendar", "abrí tablero", "olvidate de tablero"),
    ],
)
def test_alias_compatibility_keeps_teaching_resolving_and_forgetting(
    build: Builder, language: str, alias: str, teach_text: str, use_text: str, forget_text: str,
) -> None:
    first, first_executor, first_cloud = build()
    taught = first.finish(teach_text, language)
    first.close()

    assert [entry["line"] for entry in taught.actions] == ["remember: " + ALIAS_LINE]
    assert [entry["status"] for entry in taught.actions] == [DONE]
    assert memory.Memory().resolve(alias, language) == ALIAS_LINE
    assert memory.Memory().items(language) == [(alias, ALIAS_LINE)]
    assert recall_facts() == [] and first_executor.ran == [] and first_cloud.calls == []
    second, second_executor, second_cloud = build()
    used = second.finish(use_text, language)
    assert second_executor.ran == [ALIAS_LINE] and second_cloud.calls == [] and used.error == ""
    second.start()
    forgotten = second.finish(forget_text, language)
    assert [entry["line"] for entry in forgotten.actions] == [f'forget "{alias}"']
    assert [entry["status"] for entry in forgotten.actions] == [DONE]
    assert memory.Memory().resolve(alias, language) is None
    second.close()
    third, third_executor, third_cloud = build()
    third.finish(use_text, language)
    assert ALIAS_LINE not in third_executor.ran and [call[0] for call in third_cloud.calls] == [use_text]
    assert recall_facts() == []


@pytest.mark.parametrize(
    ("language", "open_text", "delete_text"),
    [
        ("en", "open downloads folder", "delete the file"),
        ("es", "abrí la carpeta Descargas", "borrá el archivo"),
    ],
)
def test_ordinary_file_commands_are_not_hijacked_by_memory(
    build: Builder, support_dir: Path, language: str, open_text: str, delete_text: str,
) -> None:
    downloads = support_dir / "Downloads"
    downloads.mkdir()
    live, executor, cloud = build()
    opened = live.finish(open_text, language)
    assert executor.ran == [f'open_path "{downloads}"'] and opened.error == "" and cloud.calls == []
    live.start()
    live.finish(delete_text, language)
    assert executor.ran == [f'open_path "{downloads}"'] and [call[0] for call in cloud.calls] == [delete_text]
    assert recall_facts() == [] and memory.Memory().items(language) == []


@pytest.mark.parametrize(
    ("language", "key", "value", "ask_text", "mutation_texts"),
    [
        ("en", "project name", "Maple-42", "what is the value of the project name",
         ["remember the fact that favorite drink is flat white", "update the fact project name to Oak-7",
          "forget the fact project name", "clear all memory"]),
        ("es", "nombre del proyecto", "Maple-42", "qué recordás sobre el nombre del proyecto",
         ["recordá el hecho de que el desayuno favorito es café con leche",
          "actualizá el hecho del nombre del proyecto a Roble-7",
          "olvidá el hecho del nombre del proyecto", "borrá toda la memoria"]),
    ],
)
def test_untrusted_context_cannot_change_facts_and_resets_afterward(
    build: Builder, language: str, key: str, value: str, ask_text: str, mutation_texts: list[str],
) -> None:
    original = fact_for(global_scope(), key, value)
    transaction.remember(original, str(Path(store.default_path())))
    live, executor, cloud = build()
    with access.untrusted():
        for text in mutation_texts:
            live.start()
            report = live.finish(text, language)
            assert report.answer == message(language, "refused")
            assert report.actions == [] and recall_facts() == [original]
            assert executor.ran == [] and cloud.calls == []
    live.start()
    asked = live.finish(ask_text, language)
    assert asked.answer == reply(Command(CommandKind.ASK, key), language, value)
    assert access.trusted() is True and executor.ran == [] and cloud.calls == []
