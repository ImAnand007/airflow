from __future__ import annotations

from pathlib import Path

import pytest

LABELLED = """\
verified: {macos: "26.2", interfaces: [en]}
skills:
  create folder:
    app: com.apple.Notes
    does: makes a folder
    parameters: [name]
    steps:
    - press button "New folder"
    - type textfield "Name" "{name}"
    - press button "OK"
    expects: ['row "{name}"']
requests:
- ask: make a folder called {name} in Notes
  lang: en
  lines: [open_app "com.apple.Notes", 'run "create folder" "{name}"']
- ask: creá una carpeta llamada {name} en Notas
  lang: es
  lines: [open_app "com.apple.Notes", 'run "create folder" "{name}"']
apps:
  com.apple.Notes:
    name: Notes
    effects: {press button "New folder": [textfield "Name"]}
    commands: {File > New Folder: cmd+shift+n}
"""
SHORTCUTS = """\
verified: {macos: "26.2", interfaces: [en]}
skills:
  write note:
    app: com.example.editor
    does: writes a note
    parameters: [text]
    steps: [key cmd+n, 'type "{text}"']
    expects: [button "Done", 'row "{text}"']
requests:
- {ask: 'note {text}', lang: en, lines: ['run "write note" "{text}"']}
- {ask: 'anotá {text}', lang: es, lines: ['run "write note" "{text}"']}
apps:
  com.example.editor: {name: Editor, effects: {key cmd+n: [button "Done"]}}
"""


def ship(monkeypatch: pytest.MonkeyPatch, folder: Path, *files: str, interface: str = "en") -> None:
    """Make these files what comes with the app, on a Mac of its own that shows its apps in this language."""
    base = folder / "base"
    base.mkdir()
    for number, content in enumerate(files):
        (base / f"{number}.yaml").write_text(content, encoding="utf-8")

    names = {"WORLD_FILE": "world.yaml", "WORLD_BASE": "base", "APP_NOTES": "notes.json"}
    for variable, name in names.items():
        monkeypatch.setenv(f"FREEFALL_{variable}", str(folder / name))
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_INTERFACE", interface)
