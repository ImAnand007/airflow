"""What this user means by a word: "calendario" -> `open_url "https://example.com/calendar"`.

Someone who keeps a calendar on a page says "abrime el calendario" and wants that page, not the
calendar app the Mac ships. This module holds such preferences: one folded name per language mapped
to one action line, learned by voice ("cuando digo calendario abrí mi calendario") and kept in a
JSON file on the Mac. Only aliases are stored, no transcripts, no history, so the file holds
nothing but what the user meant and is safe to keep between sessions.

It deliberately does not import `runtime.fast`: the caller injects the resolver that turns a
spoken target into an action line, so this module stays the store and the voice-pattern parser,
never a brain.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone

import yaml

from . import actions
from . import environment, support
from . import lang as L
from .recall import access

FILE_NAME = "memory.json"
VERSION = 1
# Only these verbs name a destination a preference can mean (not press/type/key, which are gestures).
OPEN_VERBS = ("open_app", "open_url", "open_path")

_PLACEHOLDER = re.compile(r"\{(name|target)\}")
# Everything punctuation-like goes, so `recordá que "calendario" es ...` folds to plain words.
_PUNCTUATION = re.compile(r"[^\w\s]+")
_CFG: dict | None = None
_COMPILED: dict[tuple[str, str], list[re.Pattern]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(text: str) -> str:
    """Folded, punctuation-free, single-spaced form: what both the text and the patterns match on."""
    return " ".join(_PUNCTUATION.sub(" ", L.fold(text)).split())


def config() -> dict:
    """The teaching patterns of data/memory.yaml, per language. Cached: it never changes at run time."""
    global _CFG
    if _CFG is None:
        try:
            with open(os.path.join(L.ROOT, "data", "memory.yaml"), encoding="utf-8") as f:
                _CFG = yaml.safe_load(f) or {}
        except OSError:
            _CFG = {}
    return _CFG


def _compile(pattern: str) -> re.Pattern:
    """One spoken pattern -> a regex whose `{name}` / `{target}` are the only free parts.

    Literal words become escaped tokens joined by `\\s+`, so a placeholder swallows the spoken
    name or destination even when it is several words long.
    """
    parts: list[str] = []
    for i, chunk in enumerate(_PLACEHOLDER.split(pattern)):
        if i % 2:
            parts.append(f"(?P<{chunk}>.+?)")
        else:
            parts.extend(re.escape(word) for word in _norm(chunk).split())
    return re.compile(r"^\s*" + r"\s+".join(parts) + r"\s*$")


def _compiled(kind: str, lang: str) -> list[re.Pattern]:
    """The regexes for `teach` or `forget`, longest pattern first so the specific one wins."""
    key = (kind, lang)
    if key not in _COMPILED:
        patterns = (config().get(lang) or {}).get(kind) or []
        _COMPILED[key] = [_compile(p) for p in sorted(patterns, key=len, reverse=True)]
    return _COMPILED[key]


def _match(text: str, kind: str, lang: str) -> re.Match | None:
    folded = _norm(text)
    for rx in _compiled(kind, lang):
        match = rx.match(folded)
        if match:
            return match
    return None


def parse_teach(text: str, lang: str) -> tuple[str, str] | None:
    """("name", "target") from a sentence that teaches an alias, or None if it is not one.

    Both spans come back folded and punctuation-free, which is how the alias is stored and how
    the resolver expects the target words.
    """
    match = _match(text, "teach", lang)
    if match is None:
        return None
    groups = match.groupdict()
    if "name" not in groups or "target" not in groups:
        return None
    return groups["name"], groups["target"]


def parse_forget(text: str, lang: str) -> str | None:
    """The folded name from a sentence that forgets an alias, or None if it is not one."""
    match = _match(text, "forget", lang)
    return match.group("name") if match else None


def default_path() -> str:
    """Where the memory lives when no path is given: `FREEFALL_MEMORY`, else the app-support file."""
    chosen = environment.variable("MEMORY")

    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


class Memory:
    """The aliases of one Mac, at `path` or FREEFALL_MEMORY or the app-support default.

    A missing or unreadable file is an empty memory, never an error: the agent should start
    fresh rather than refuse to run. Every write is atomic, so a crash cannot leave half a file.
    """

    def __init__(self, path: str | None = None):
        self.path = os.path.expanduser(path) if path else default_path()
        self._data = self._read()

    def _read(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {"version": VERSION, "aliases": {}}
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return {"version": VERSION, "aliases": {}}
        aliases = data.get("aliases")
        if not isinstance(aliases, dict):
            return {"version": VERSION, "aliases": {}}
        clean = {}
        for lang, entries in aliases.items():
            if isinstance(entries, dict):
                clean[str(lang)] = {str(k): v for k, v in entries.items() if isinstance(v, dict)}
        return {"version": VERSION, "aliases": clean}

    def _write(self) -> None:
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".memory-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def resolve(self, name: str, lang: str) -> str | None:
        """The action line this user means by `name`, or None when they never taught one."""
        entry = self._data["aliases"].get(lang, {}).get(L.fold(name).strip())
        return entry.get("line") if entry else None

    def learn(self, name: str, lang: str, line: str) -> None:
        """Remember that `name` means `line`. Only a destination verb and a valid line are accepted."""
        access.require_trusted()
        action = actions.parse_line(line)
        if action is None or action.verb not in OPEN_VERBS:
            raise ValueError(f"memory holds only {', '.join(OPEN_VERBS)} lines: {line!r}")
        folded = L.fold(name).strip()
        if not folded:
            raise ValueError("a memory alias needs a name")
        table = self._data["aliases"].setdefault(lang, {})
        old = table.get(folded) or {}
        table[folded] = {"line": action.line(), "count": int(old.get("count", 0)), "updated": _now()}
        self._write()

    def forget(self, name: str, lang: str) -> bool:
        """Drop the alias; True when there was one."""
        access.require_trusted()
        table = self._data["aliases"].get(lang)
        if not table:
            return False
        removed = table.pop(L.fold(name).strip(), None) is not None
        if removed:
            if not table:
                del self._data["aliases"][lang]
            self._write()
        return removed

    def items(self, lang: str) -> list[tuple[str, str]]:
        """Every (folded name, action line) of a language, name-sorted so a listing is stable."""
        table = self._data["aliases"].get(lang) or {}
        return sorted((name, entry.get("line", "")) for name, entry in table.items())

    def note_use(self, name: str, lang: str) -> None:
        """Count one use of an alias: the signal of the preference the user actually has.

        An unknown name is ignored, so a stale call never invents an alias.
        """
        access.require_trusted()
        entry = self._data["aliases"].get(lang, {}).get(L.fold(name).strip())
        if not entry:
            return
        entry["count"] = int(entry.get("count", 0)) + 1
        self._write()

    def teach(self, text: str, lang: str, resolver: Callable[[str, str], str | None]) -> str | None:
        """Learn from a spoken sentence.

        The words are parsed by `parse_teach` and the target is turned into an action line by the
        injected `resolver`. None when the sentence is not a teaching one or the target is unknown.
        """
        access.require_trusted()
        parsed = parse_teach(text, lang)
        if parsed is None:
            return None
        name, target = parsed
        line = resolver(target, lang)
        if line is None:
            return None
        self.learn(name, lang, line)
        return line


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m runtime.memory", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="the aliases of one language, or of every language")
    p.add_argument("lang", nargs="?")
    p = sub.add_parser("set", help="teach one alias: set <lang> <name> <action line>")
    p.add_argument("lang")
    p.add_argument("name")
    p.add_argument("line")
    p = sub.add_parser("forget", help="drop one alias")
    p.add_argument("lang")
    p.add_argument("name")
    a = ap.parse_args(argv)
    mem = Memory()
    if a.cmd == "list":
        langs = [a.lang] if a.lang else sorted(mem._data["aliases"])
        for lang in langs:
            for name, line in mem.items(lang):
                print(f"{name}\t{line}" if a.lang else f"{lang}\t{name}\t{line}")
        return 0
    if a.cmd == "set":
        try:
            mem.learn(a.name, a.lang, a.line)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        return 0
    if a.cmd == "forget":
        return 0 if mem.forget(a.name, a.lang) else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
