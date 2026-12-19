import json

import pytest

from runtime import memory


def fill(pattern: str, name: str, target: str) -> str:
    return pattern.replace("{name}", name).replace("{target}", target)


# --- store: learn / resolve / forget ------------------------------------------------------

def test_learn_resolve_and_forget(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    line = 'open_url "https://calendar.google.com"'
    assert mem.resolve("calendario", "es") is None
    mem.learn("Calendario", "es", line)
    assert mem.resolve("calendario", "es") == line
    assert mem.resolve("CALENDARIO", "es") == line
    assert mem.resolve("calendário", "es") == line          # accents fold away
    assert mem.resolve("calendario", "en") is None          # per language
    assert mem.items("es") == [("calendario", line)]
    assert mem.items("en") == []
    assert mem.forget("Calendario", "es") is True
    assert mem.forget("calendario", "es") is False
    assert mem.resolve("calendario", "es") is None


def test_accents_and_case_are_folded_when_stored_and_found(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    mem.learn("Configuración", "es", 'open_app "System Settings"')
    assert mem.resolve("configuracion", "es") == 'open_app "System Settings"'
    assert mem.resolve("CONFIGURACIÓN", "es") == 'open_app "System Settings"'
    assert mem.items("es") == [("configuracion", 'open_app "System Settings"')]


def test_a_line_is_stored_in_its_canonical_form(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    mem.learn("notas", "es", 'open_app   "Notes"')
    assert mem.resolve("notas", "es") == 'open_app "Notes"'


def test_note_use_counts_and_survives_a_relearn(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    mem.learn("calendario", "es", 'open_url "https://calendar.google.com"')
    mem.note_use("calendario", "es")
    mem.note_use("Calendario", "es")
    mem.note_use("nunca enseñado", "es")                    # an unknown name is ignored
    mem.learn("calendario", "es", 'open_app "Calendar"')    # a new meaning keeps the count
    assert mem.resolve("calendario", "es") == 'open_app "Calendar"'
    data = json.loads((tmp_path / "memory.json").read_text(encoding="utf-8"))
    assert data["aliases"]["es"]["calendario"]["count"] == 2


@pytest.mark.parametrize(
    "line",
    ["key cmd+l", "press #3", "done", 'confirm "¿Mando el mail?"', "not a line", "open_app", ""],
)
def test_only_destination_lines_are_accepted(tmp_path, line):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    with pytest.raises(ValueError):
        mem.learn("cualquiera", "es", line)
    assert mem.items("es") == []


def test_an_empty_name_is_rejected(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    with pytest.raises(ValueError):
        mem.learn("  ", "es", 'open_app "Notes"')


# --- the file itself ----------------------------------------------------------------------

def test_a_missing_file_is_an_empty_memory(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    assert mem.items("es") == []
    assert mem.resolve("calendario", "es") is None


def test_a_corrupt_file_is_an_empty_memory_and_a_write_recovers_it(tmp_path):
    path = tmp_path / "memory.json"
    mem = memory.Memory(str(path))
    path.write_text("{ this is not json", encoding="utf-8")
    assert memory.Memory(str(path)).items("es") == []
    memory.Memory(str(path)).learn("calendario", "es", 'open_app "Calendar"')
    assert memory.Memory(str(path)).resolve("calendario", "es") == 'open_app "Calendar"'
    path.write_text('{"version": 99, "aliases": {"es": {"x": {"line": "done"}}}}', encoding="utf-8")
    assert memory.Memory(str(path)).items("es") == []


def test_a_write_is_atomic_and_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "memory.json"
    mem = memory.Memory(str(path))
    mem.learn("calendario", "es", 'open_url "https://calendar.google.com"')
    mem.note_use("calendario", "es")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["memory.json"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert set(data) == {"version", "aliases"}


def test_the_path_is_the_argument_then_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_MEMORY", str(tmp_path / "env.json"))
    assert memory.Memory().path == str(tmp_path / "env.json")
    assert memory.Memory(str(tmp_path / "given.json")).path == str(tmp_path / "given.json")
    # No path and no FREEFALL_MEMORY: the app-support default. HOME is moved so the real Mac is never read.
    monkeypatch.delenv("FREEFALL_MEMORY")
    monkeypatch.delenv("CHE_MEMORY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert memory.Memory().path == str(tmp_path / "Library/Application Support/Freefall/memory.json")


def test_the_older_memory_variable_still_names_the_file(tmp_path, monkeypatch):
    monkeypatch.delenv("FREEFALL_MEMORY", raising=False)
    monkeypatch.setenv("CHE_MEMORY", str(tmp_path / "old.json"))

    assert memory.Memory().path == str(tmp_path / "old.json")


# --- teaching and forgetting by voice -----------------------------------------------------

def test_every_teaching_and_forgetting_pattern_of_each_language():
    cfg = memory.config()
    for lang in ("es", "en"):
        teach = cfg[lang]["teach"]
        assert len(teach) >= 6, lang
        for pattern in teach:
            text = fill(pattern, "mi palabra", "google calendar")
            assert memory.parse_teach(text, lang) == ("mi palabra", "google calendar"), pattern
        forget = cfg[lang]["forget"]
        assert len(forget) >= 4, lang
        for pattern in forget:
            text = fill(pattern, "mi palabra", "google calendar")
            assert memory.parse_forget(text, lang) == "mi palabra", pattern


def test_punctuation_and_case_do_not_matter():
    assert memory.parse_teach("Cuando digo 'calendario', abrí Google Calendar.", "es") == (
        "calendario", "google calendar")
    assert memory.parse_forget("¡Olvidate de Calendario!", "es") == "calendario"
    assert memory.parse_teach("When I say Calendar, open Google Calendar.", "en") == (
        "calendar", "google calendar")


def test_a_sentence_that_is_neither_teaching_nor_forgetting():
    assert memory.parse_teach("abrí Safari", "es") is None
    assert memory.parse_forget("abrí Safari", "es") is None
    assert memory.parse_teach("when I say calendar open google calendar", "es") is None
    assert memory.parse_forget("olvidate de calendario", "en") is None


def test_forget_about_beats_the_shorter_forget_pattern():
    # "forget {name}" alone would swallow "about x"; the longer pattern must win.
    assert memory.parse_forget("forget about calendar", "en") == "calendar"


def test_teach_resolves_through_the_injected_resolver(tmp_path):
    mem = memory.Memory(str(tmp_path / "memory.json"))
    calls: list[tuple[str, str]] = []

    def resolver(words: str, lang: str) -> str | None:
        calls.append((words, lang))
        return 'open_url "https://calendar.google.com"' if "google" in words else None

    line = mem.teach("cuando digo calendario abrí Google Calendar", "es", resolver)
    assert line == 'open_url "https://calendar.google.com"'
    assert calls == [("google calendar", "es")]
    assert mem.resolve("calendario", "es") == line

    assert mem.teach("abrí Safari", "es", resolver) is None          # not a teaching sentence
    assert mem.teach("when I say agenda open unknown thing", "en", resolver) is None   # target unknown
    assert mem.resolve("agenda", "en") is None


# --- command line -------------------------------------------------------------------------

def test_command_line_through_main(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FREEFALL_MEMORY", str(tmp_path / "memory.json"))
    line = 'open_url "https://calendar.google.com"'
    assert memory.main(["set", "es", "calendario", line]) == 0
    assert memory.main(["set", "en", "calendar", line]) == 0

    assert memory.main(["list", "es"]) == 0
    assert capsys.readouterr().out == f"calendario\t{line}\n"

    assert memory.main(["list"]) == 0
    assert capsys.readouterr().out.splitlines() == [f"en\tcalendar\t{line}", f"es\tcalendario\t{line}"]

    assert memory.main(["forget", "es", "calendario"]) == 0
    assert memory.main(["forget", "es", "calendario"]) == 1
    assert memory.main(["list", "es"]) == 0
    assert capsys.readouterr().out == ""

    assert memory.main(["set", "es", "x", "key cmd+l"]) == 2
    assert "error" in capsys.readouterr().err
