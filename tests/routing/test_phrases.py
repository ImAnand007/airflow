"""Every spoken command of the catalogue, checked against the fast path.

`data/eval/phrases.<lang>.jsonl` is the catalogue: what real people say to a computer,
written the way a speech recogniser would write it. This module loads it and asserts that
`Router().parse` returns exactly the steps the catalogue expects, one test per command.

A command the rules do not understand yet carries an `"xfail"` reason in its line; it is
marked `xfail(strict=True)`, so the suite stays green while the gap is visible, and turns
red the moment the runtime is fixed and the mark must be removed.

The router is driven through fakes only (AGENTS.md rule 2): the installed-app index, the
fuzzy resolver, the default browser and the standard folders are supplied by the test, so
nothing depends on this Mac.
"""
from __future__ import annotations

import json
import os

import pytest

from runtime.fast import Router

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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


FAKE_HOME = os.path.expanduser("~")
FAKE_FOLDERS = {
    FAKE_HOME,
    "/Applications",
    os.path.join(FAKE_HOME, "Desktop"),
    os.path.join(FAKE_HOME, "Documents"),
    os.path.join(FAKE_HOME, "Downloads"),
    os.path.join(FAKE_HOME, "Movies"),
    os.path.join(FAKE_HOME, "Music"),
    os.path.join(FAKE_HOME, "Pictures"),
}


@pytest.fixture
def fake_router():
    """A router whose apps, resolver, browser and standard folders do not touch this Mac."""
    router = Router(
        apps_index=lambda: dict(FAKE_APPS),
        apps_resolve=lambda name, cutoff=0.72, prefix=True: None,
        is_folder=lambda path: path in FAKE_FOLDERS,
    )
    router.browser_path = lambda: FAKE_APPS["safari"]
    return router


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


def _actual(entry: dict, router: Router) -> list[dict]:
    """The router's answer, reduced to the fields the catalogue checks."""
    steps = router.parse(entry["say"], entry["lang"], final=True, site=entry["site"])
    out = []
    for s in steps:
        step = {"status": s.status}
        if s.line:
            step["line"] = s.line
        if s.ordinal:
            step["ordinal"] = s.ordinal
        out.append(step)
    return out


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
def test_phrase(entry: dict, fake_router: Router):
    want = _expected(entry)
    got = _actual(entry, fake_router)
    assert got == want, f"{entry['say']!r}: expected {want}, got {got}"
