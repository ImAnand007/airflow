"""Every spoken command of the catalogue, checked against the fast path.

`data/eval/phrases.<lang>.jsonl` is the catalogue: what real people say to a computer,
written the way a speech recogniser would write it. This module loads it and asserts that
`Router().parse` returns exactly the steps the catalogue expects, one test per command.

A command the rules do not understand yet carries an `"xfail"` reason in its line; it is
marked `xfail(strict=True)`, so the suite stays green while the gap is visible, and turns
red the moment the runtime is fixed and the mark must be removed.

The router is driven through fakes only (AGENTS.md rule 2): the installed-app index, the
fuzzy resolver and the default browser are replaced, so nothing depends on this Mac. The
only real-machine read left is `os.path.isdir` on the standard folders, which the router
itself uses; a command whose folder does not exist here is skipped, not failed.
"""
from __future__ import annotations

import json
import os

import pytest

from runtime import apps
from runtime import fast
from runtime.fast import Router

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL_DIR = os.path.join(ROOT, "data", "eval")
LANGS = ("es", "en")

# The apps the catalogue may name, with the paths their action lines are built from.
FAKE_APPS = {
    "safari": "/Applications/Safari.app",
    "notes": "/System/Applications/Notes.app",
    "notas": "/System/Applications/Notes.app",
    "voice memos": "/System/Applications/VoiceMemos.app",
    "notas de voz": "/System/Applications/VoiceMemos.app",
    "calendar": "/System/Applications/Calendar.app",
    "calendario": "/System/Applications/Calendar.app",
    "maps": "/System/Applications/Maps.app",
    "mapas": "/System/Applications/Maps.app",
    "music": "/System/Applications/Music.app",
    "musica": "/System/Applications/Music.app",
    "finder": "/System/Library/CoreServices/Finder.app",
    "system settings": "/System/Applications/System Settings.app",
    "ajustes del sistema": "/System/Applications/System Settings.app",
    "calculator": "/System/Applications/Calculator.app",
    "calculadora": "/System/Applications/Calculator.app",
}


@pytest.fixture(autouse=True)
def fake_machine(monkeypatch):
    """No test in this module may look at the installed apps or the real browser."""
    monkeypatch.setattr(apps, "index", lambda: dict(FAKE_APPS))
    monkeypatch.setattr(apps, "resolve", lambda name, cutoff=0.72, prefix=True: None)
    monkeypatch.setattr(fast, "default_browser", lambda: FAKE_APPS["safari"])


def _load(lang: str) -> list[dict]:
    path = os.path.join(EVAL_DIR, f"phrases.{lang}.jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _expected(entry: dict) -> list[dict]:
    """The catalogue's expectation, with {home} resolved to this machine's home."""
    home = os.path.expanduser("~")
    steps = []
    for want in entry["expect"]:
        step = {"status": want["status"]}
        if "line" in want:
            step["line"] = want["line"].replace("{home}", home)
        if want.get("ordinal"):
            step["ordinal"] = want["ordinal"]
        steps.append(step)
    return steps


def _actual(entry: dict) -> list[dict]:
    """The router's answer, reduced to the fields the catalogue checks."""
    steps = Router().parse(entry["say"], entry["lang"], final=True, site=entry["site"])
    out = []
    for s in steps:
        step = {"status": s.status}
        if s.line:
            step["line"] = s.line
        if s.ordinal:
            step["ordinal"] = s.ordinal
        out.append(step)
    return out


def _missing_folder(entry: dict) -> str | None:
    """A folder command whose folder is absent here cannot be judged; skip it."""
    if entry["group"] != "folders":
        return None
    line = _expected(entry)[0].get("line", "")
    path = line.split('"')[1] if '"' in line else ""
    if path and not os.path.isdir(path):
        return f"{path} does not exist on this machine"
    return None


def _cases() -> list:
    cases = []
    for lang in LANGS:
        for i, entry in enumerate(_load(lang)):
            entry = dict(entry, lang=lang)
            marks = []
            if entry.get("xfail"):
                marks.append(pytest.mark.xfail(reason=entry["xfail"], strict=True))
            ident = f"{lang}-{i:03d}-{entry['group']}-{entry['say']}"
            cases.append(pytest.param(entry, marks=marks, id=ident))
    return cases


CASES = _cases()


@pytest.mark.parametrize("entry", CASES)
def test_phrase(entry: dict):
    missing = _missing_folder(entry)
    if missing:
        pytest.skip(missing)
    want = _expected(entry)
    got = _actual(entry)
    assert got == want, f"{entry['say']!r}: expected {want}, got {got}"
