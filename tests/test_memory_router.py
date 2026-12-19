"""The router consults a remembered preference before it resolves an `open` target.

`Router(memory=...)` asks the memory for the clause's target (articles, generic head nouns and
fillers already gone, folded) before it looks at the installed apps, the folders or the sites: a
remembered name is what the user meant. The memory is a fake here (AGENTS.md rule 2) that only
exposes the two methods the router uses, `resolve` and `note_use`.
"""
from __future__ import annotations

import pytest

from runtime import apps
from runtime import fast
from runtime.fast import READY, Router


@pytest.fixture(autouse=True)
def fake_machine(monkeypatch):
    """No test here may look at the installed apps or the real browser."""
    idx = {"safari": "/Applications/Safari.app", "notes": "/System/Applications/Notes.app",
           "notas": "/System/Applications/Notes.app", "calendar": "/System/Applications/Calendar.app",
           "calendario": "/System/Applications/Calendar.app"}
    monkeypatch.setattr(apps, "index", lambda: idx)
    monkeypatch.setattr(apps, "resolve", lambda name, cutoff=0.72, prefix=True: None)
    monkeypatch.setattr(fast, "default_browser", lambda: "/Applications/Safari.app")


class FakeMemory:
    """The two methods the router uses, plus a log of the uses it counted."""

    def __init__(self, lines: dict | None = None):
        self.lines = dict(lines or {})
        self.used: list[tuple[str, str]] = []

    def resolve(self, name: str, lang: str) -> str | None:
        return self.lines.get((name, lang))

    def note_use(self, name: str, lang: str) -> None:
        self.used.append((name, lang))


def lines(steps):
    return [(s.status, s.line) for s in steps]


def test_a_remembered_name_wins_over_an_installed_app():
    mem = FakeMemory({("calendario", "es"): 'open_url "https://calendar.google.com"'})
    assert lines(Router(memory=mem).parse("abrime el calendario", "es", final=True)) == [
        (READY, 'open_url "https://calendar.google.com"')]


def test_without_a_memory_the_installed_app_still_wins():
    assert lines(Router().parse("abrime el calendario", "es", final=True)) == [
        (READY, 'open_app "Calendar"')]


def test_a_remembered_name_is_ready_before_the_clause_closes():
    mem = FakeMemory({("notas", "es"): 'open_app "Notes"'})
    assert lines(Router(memory=mem).parse("abrime las notas", "es")) == [(READY, 'open_app "Notes"')]
    assert mem.used == []                                    # nothing is counted on a partial parse


def test_parsing_counts_nothing_and_names_what_it_remembered():
    mem = FakeMemory({("notas", "es"): 'open_app "Notes"'})
    steps = Router(memory=mem).parse("abrime las notas", "es", final=True)
    assert [s.remembered for s in steps] == ["notas"]        # the caller counts the use, once the action ran
    assert mem.used == []                                    # a parse is repeated many times per sentence


def test_the_memory_is_asked_with_the_cleaned_target():
    mem = FakeMemory({("notas", "es"): 'open_app "Notes"'})
    assert lines(Router(memory=mem).parse("abrime la app de notas", "es", final=True)) == [
        (READY, 'open_app "Notes"')]
    assert [s.remembered for s in Router(memory=mem).parse("abrime la app de notas", "es", final=True)] == ["notas"]


def test_a_remembered_name_wins_over_a_known_site():
    mem = FakeMemory({("youtube", "es"): 'open_url "https://invidious.example"'})
    assert lines(Router(memory=mem).parse("abrime YouTube", "es", final=True)) == [
        (READY, 'open_url "https://invidious.example"')]


def test_a_name_the_memory_does_not_know_falls_through():
    mem = FakeMemory()
    assert lines(Router(memory=mem).parse("abrime el calendario", "es", final=True)) == [
        (READY, 'open_app "Calendar"')]
    assert mem.used == []
