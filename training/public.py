"""A copy of the training data with nothing of the user's in it, for training off this Mac.

    python -m training.public            # writes data/public/ and prints an audit

What goes out is decided element by element and source by source, by allow-listing:
  - only approved public fixtures are kept: screens whose metadata says `public`/`approved`, or
    HTML-derived pages (`html: true`) from the public catalogue; local captures of apps the user
    worked in are left out by default;
  - whole screens of apps that show the user's content are left out (BLOCKED);
  - rows and cells are dropped everywhere (file names, notes, lists, including web pages),
    except the section names of the System Settings sidebar;
  - menu items without a keyboard shortcut are dropped (recent folders, history, bookmarks and
    window lists live there);
  - window titles are dropped;
  - any remaining label that contains the user's name, account name, computer name, an e-mail
    address, a home path or a long number is dropped.
Commands that point at a dropped element are dropped too. Every serialized field (nested rows,
messages, candidates and the human-review audit) is scanned before any staging or upload file is
written; the files go to a staging folder and are moved into a fresh data/public/ only when the
scan finds nothing, and on a hit nothing is written and the previous output is left untouched.
"""
from __future__ import annotations

import getpass
import json
import os
import random
import re
import shutil
import subprocess

from runtime import environment
from runtime import lang as L
from runtime.axtree import ROOT, Snapshot
from action import prompt as P
from action.prefilter import Prefilter

from . import gold as G
from . import screens
from .build import cut

OUT = environment.variable("PUBLIC_OUT") or os.path.join(ROOT, "data", "public")
SRC = os.path.join(ROOT, "data", "train")
BLOCKED = ("app-music", "app-maps", "app-weather", "app-textedit", "app-preview", "app-app-store", "app-voicememo",
           "app-shortcuts", "app-games", "app-image-capture",      # windows that show the owner's own things
           "notes", "calendar", "reminders", "music", "maps", "weather", "textedit", "preview", "appstore",
           "safari-empty", "finder-apps", "settings-01", "settings-02", "settings-03",
           "settings-11", "settings-14")      # Wi-Fi, Bluetooth, network, wallpaper names, per-app notifications
# A row is not allowed to carry a field named like user content or a credential, even when no
# account identifier happens to match; the exporter only emits the training schema.
PRIVATE_FIELDS = frozenset({"password", "secret", "token", "api_key", "transcript", "window", "texts",
                            "field_values", "private", "user_data"})


def approved_public(meta: dict) -> bool:
    """Whether a saved screen belongs to the approved public fixtures.

    Local captures (the user's apps, sites or files) are not public by default. An explicit
    `public`/`approved` marker or an HTML-derived public page (`html: true`) is required.
    """
    src = meta.get("source") or {}
    if meta.get("public") is True or meta.get("approved") is True:
        return True
    if src.get("public") is True or src.get("approved") is True:
        return True
    return bool(src.get("url")) and src.get("html") is True


def identifiers() -> re.Pattern:
    user = getpass.getuser()
    full = subprocess.run(["/usr/bin/id", "-F"], capture_output=True, text=True).stdout
    host = subprocess.run(["/usr/sbin/scutil", "--get", "ComputerName"], capture_output=True, text=True).stdout
    local = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout
    words = {user} | set(re.findall(r"\w{4,}", full)) | {w for w in re.findall(r"\w{5,}", host + " " + local) if L.fold(w) not in ("macbook",)}
    words = {L.fold(w) for w in words if w}
    return re.compile("|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r"|[\w.+-]+@[\w-]+\.\w+|/users/|\d{7,}")


def scan_fields(folder: str, rx: re.Pattern) -> list[str]:
    """Every identifier the pattern finds in the serialized files of `folder`, folded and sorted.

    The scan reads the files that would be uploaded, so it covers every field of every row (and
    the human-review file), not just the ones the sanitizer happened to look at.
    """
    hits = set()
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            hits |= {m.group(0) for m in rx.finditer(L.fold(f.read()))}
    return sorted(hits)


def _field_strings(value):
    """Every string (and key name) inside a serialized row, at any nesting depth."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _field_strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _field_strings(v)
    elif value is not None:
        yield str(value)


def scan_serialized(files: dict[str, list[dict]], audit: str, rx: re.Pattern) -> list[str]:
    """Check all serialized fields in memory, before a staging or upload file is written."""
    hits: set[str] = set()
    for rows in files.values():
        for row in rows:
            for field in _field_strings(row):
                hits |= {m.group(0) for m in rx.finditer(L.fold(field))}
    for field in _field_strings(audit):
        hits |= {m.group(0) for m in rx.finditer(L.fold(field))}
    return sorted(hits)


def _private_field_names(files: dict[str, list[dict]]) -> list[str]:
    names: set[str] = set()

    def walk(value) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                if str(k).strip().lower() in PRIVATE_FIELDS:
                    names.add(str(k).strip().lower())
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)

    for rows in files.values():
        for row in rows:
            walk(row)
    return sorted(names)


def _publish_fresh(staging: str, out: str) -> None:
    """Replace `out` with exactly the staged files: no stale upload from an earlier run stays."""
    if os.path.isdir(out) and not os.path.islink(out):
        shutil.rmtree(out)
    elif os.path.exists(out) or os.path.islink(out):
        os.remove(out)
    os.makedirs(out, exist_ok=True)
    for name in os.listdir(staging):
        os.replace(os.path.join(staging, name), os.path.join(out, name))


def stage_and_publish(files: dict[str, list[dict]], audit: str, rx: re.Pattern, out: str) -> tuple[list[str], int]:
    """Write the export to a staging folder, scan it, and move it into a fresh `out` only if clean.

    All serialized fields are checked in memory first; on any hit nothing is written to disk
    (no staging files, no upload files) and `out` is left as it was. On a clean scan the files
    are written to staging, scanned again as they would be uploaded, and moved into `out` after
    removing any previous export. Returns (hits, bytes): an empty hit list means the files are
    now in `out`.
    """
    staging = out.rstrip("/") + ".staging"
    shutil.rmtree(staging, ignore_errors=True)
    serialized = {name: "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows) for name, rows in files.items()}
    size = sum(len(text.encode()) for text in serialized.values()) + len(audit.encode())
    bad_fields = _private_field_names(files)
    hits = sorted(set(scan_serialized(files, audit, rx)) | set(bad_fields))
    if hits:
        return hits, size
    try:
        os.makedirs(staging)
        for name, text in serialized.items():
            with open(os.path.join(staging, name), "w", encoding="utf-8") as f:
                f.write(text)
        with open(os.path.join(staging, "AUDIT.txt"), "w", encoding="utf-8") as f:
            f.write(audit)
        hits = scan_fields(staging, rx)
        if hits:
            return hits, size
        _publish_fresh(staging, out)
        return [], size
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def sanitize(meta: dict, snap: Snapshot, rx: re.Pattern, sidebar: set) -> Snapshot | None:
    if not approved_public(meta) or meta["id"].startswith(BLOCKED):
        return None
    is_settings = meta["id"].startswith("settings")
    keep = []
    for e in snap.elements:
        if rx.search(L.fold(e.label)):
            continue
        if e.kind == "menu" and not e.shortcut:
            continue
        if e.kind in ("row", "cell") and not (is_settings and e.label in sidebar):
            continue
        keep.append(e)
    return Snapshot(app={"name": snap.app.get("name", ""), "bundle_id": snap.app.get("bundle_id", "")}, window="", elements=keep, texts=[])


def main(argv=None) -> int:
    rng = random.Random(0)
    rx = identifiers()
    pre = Prefilter()
    raw = {m["id"]: (m, s) for m, s in screens.all_screens() if approved_public(m)}
    root = raw.get("settings")
    sidebar = {e.label for e in root[1].elements if e.kind in ("row", "cell") and not rx.search(L.fold(e.label))} if root else set()
    scr = {}
    for sid, (meta, snap) in raw.items():
        clean = sanitize(meta, snap, rx, sidebar)
        if clean is not None:
            scr[sid] = (meta, clean)

    def ex(sid, lang, say, history, lines, kind, force=()):
        snap = scr[sid][1]
        ids = pre.top(snap, say, P.K, keep=force)
        return {"screen": sid, "lang": lang, "kind": kind, "say": say, "candidates": ids,
                "messages": P.messages(snap, ids, lang, say, history), "completion": "\n".join(lines)}

    train, held, dropped = [], {}, {"blocked screen": 0, "element removed": 0, "identifier in command": 0}
    native = [m for m, _ in scr.values() if not G.is_held(m["id"]) and m["source"].get("app")]
    for code in L.available():
        held[code] = []
        path = os.path.join(SRC, f"commands.{code}.jsonl")
        if not os.path.exists(path):
            continue
        for line in open(path, encoding="utf-8"):
            c = json.loads(line)
            if c["screen"] not in scr:
                dropped["blocked screen"] += 1
                continue
            if rx.search(L.fold(c["say"] + " " + " ".join(c["do"]))):
                dropped["identifier in command"] += 1
                continue
            snap = scr[c["screen"]][1]
            c["do"] = G.fix(snap, c["do"])
            gold = tuple(int(i) for l in c["do"] for i in re.findall(r"#(\d+)", l))
            if any(snap.get(i) is None for i in gold):
                dropped["element removed"] += 1
                continue
            is_held = G.is_held(c["screen"])
            full = ex(c["screen"], code, c["say"], [], c["do"] + ["done"], "full", force=() if is_held else gold)
            full["gold_in_list"] = all(i in full["candidates"] for i in gold)
            (held[code] if is_held else train).append(full)
            part = cut(c["say"], rng)
            if part and rng.random() < (0.2 if is_held else 0.35):
                (held[code] if is_held else train).append(ex(c["screen"], code, part, [], ["wait"], "cut"))
            if is_held:
                continue
            if rng.random() < 0.08:
                train.append(ex(c["screen"], code, c["say"], c["do"], ["done"], "history", force=gold))
            app = scr[c["screen"]][0]["source"].get("app")
            if app and c["src"] == "teacher" and rng.random() < 0.08:
                others = [m for m in native if m["source"].get("app") != app] + [m for m, _ in scr.values() if not G.is_held(m["id"]) and "url" in m["source"]]
                train.append(ex(rng.choice(others)["id"], code, c["say"], [], [f'open_app "{app}"'], "elsewhere"))
    rng.shuffle(train)
    files = {"selector.valid.jsonl": train[:300], "selector.train.jsonl": train[300:]}
    files.update({f"heldout.{code}.jsonl": rows for code, rows in held.items()})
    # Every distinct label of every kept screen, native and web alike, for a human read before
    # anything is uploaded.
    audit = "".join(f"== {sid}\n" + "\n".join(sorted({f"{e.kind}: {e.label}" + (f"  [{e.shortcut}]" if e.shortcut else "") for e in snap.elements})) + "\n"
                    for sid, (meta, snap) in sorted(scr.items()))
    kinds: dict = {}
    for r in train:
        kinds[(r["lang"], r["kind"])] = kinds.get((r["lang"], r["kind"]), 0) + 1
    print(f"screens kept {len(scr)} of {len(raw)}; left out: {sorted(s for s in raw if s not in scr)}")
    print({k: len(v) for k, v in files.items()}, "| dropped:", dropped)
    print("train by (lang, kind):", dict(sorted(kinds.items())))
    hits, size = stage_and_publish(files, audit, rx, OUT)
    print(f"size {size / 1e6:.1f} MB | identifier scan over everything to upload: {len(hits)} hits")
    if hits:
        print("STOP: nothing published, identifiers still present (masked lengths):", [len(h) for h in hits][:10])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
