"""Where the project's own models are, and fetching them the first time the app starts.

The selector and its prefilter are trained here, so no public hub has them. An app that carries
them weighs a gigabyte before it does anything; a light one carries a list instead
(`data/models.lock.json`: every file, its size and its SHA-256) and the address they are kept at
(`data/models.yaml`: base_url), and fetches them once, into the user's own folder, with the
progress shown. A file is kept only when its digest is the one the list names; a download that
was cut is taken up where it stopped.

    models.path("selector")              # the folder, or None when it is not on this machine
    models.missing()                     # what a start would have to fetch
    models.ensure(on_progress=show)      # fetch it; raises ModelsError when it cannot

A checkout that has `models/<name>` (a developer's, or an app built with the models inside) uses
those and never fetches anything.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Callable

from . import environment, support

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join(ROOT, "data", "models.lock.json")
CONFIG = os.path.join(ROOT, "data", "models.yaml")
CHUNK = 1 << 20
OFFLINE_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
OFFLINE_MISSING_MESSAGE = "the models are not on this machine and offline mode forbids fetching them"


class ModelsError(RuntimeError):
    pass


def _is_offline() -> bool:
    """Whether the environment forbids fetching project model packs."""
    value = environment.variable("MODELS_OFFLINE")

    return value is not None and value.strip().lower() in OFFLINE_TRUE_VALUES


def _system_folder() -> str:
    """The system's own place for an application's data."""
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support")
    if os.name == "nt":
        return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")

    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def home() -> str:
    """The user's folder for fetched models, where a fetch writes. FREEFALL_MODELS overrides it."""
    over = environment.variable("MODELS")
    if over:
        return os.path.expanduser(over)

    return os.path.join(_system_folder(), support.FOLDER_NAME, "models")


def legacy_home() -> str | None:
    """The older `che` folder of fetched models, still read and never written; None when overridden."""
    if environment.variable("MODELS"):
        return None

    return os.path.join(_system_folder(), support.LEGACY_FOLDER_NAME, "models")


def lock() -> dict:
    """{name: {"files": {relative path: {"bytes", "sha256"}}}} for the models this build expects."""
    try:
        with open(LOCK, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data.get("models") or {}


def config() -> dict:
    try:
        import yaml
        with open(CONFIG, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except OSError:
        return {}


def base_url() -> str:
    return str(environment.variable("MODELS_URL") or config().get("base_url") or "").rstrip("/")


def _complete(folder: str, files: dict) -> bool:
    """Every listed file is there with its size. (The digest was checked when it was fetched.)"""
    try:
        return all(os.path.getsize(os.path.join(folder, rel)) == int(meta["bytes"]) for rel, meta in files.items())
    except OSError:
        return False


def path(name: str) -> str | None:
    """The folder of model `name`: the checkout's own, else the fetched one (in Freefall's folder, then in
    the older `che` one), else None."""
    local = os.path.join(ROOT, "models", name)
    try:
        if os.path.isdir(local) and os.listdir(local):
            return local
    except OSError:
        pass
    files = (lock().get(name) or {}).get("files") or {}
    if not files:
        return None

    folders = [folder for folder in (home(), legacy_home()) if folder is not None]
    fetched = (os.path.join(folder, name) for folder in folders)

    return next((folder for folder in fetched if _complete(folder, files)), None)


def missing() -> list[str]:
    """The models the lock names that are not on this machine."""
    return [name for name in lock() if path(name) is None]


def to_fetch() -> int:
    """Bytes still to come for what is missing (what is already on disk is not counted)."""
    total = 0
    for name in missing():
        for rel, meta in ((lock().get(name) or {}).get("files") or {}).items():
            total += max(0, int(meta["bytes"]) - _have(os.path.join(home(), name, rel), int(meta["bytes"])))
    return total


def _have(target: str, size: int) -> int:
    for candidate, whole in ((target, True), (target + ".part", False)):
        try:
            n = os.path.getsize(candidate)
        except OSError:
            continue
        if whole and n == size:
            return size
        if not whole:
            return min(n, size)
    return 0


def digest(file: str) -> str:
    h = hashlib.sha256()
    with open(file, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _fetch(url: str, target: str, meta: dict, client, tick: Callable[[int], None], should_stop) -> None:
    """One file, into `target`. What a cut download left is continued; a file whose digest is
    not the listed one is thrown away and never kept."""
    size, want = int(meta["bytes"]), str(meta["sha256"])
    if os.path.exists(target) and os.path.getsize(target) == size and digest(target) == want:
        tick(size)
        return
    part = target + ".part"
    os.makedirs(os.path.dirname(target), exist_ok=True)
    for _ in range(2):
        at = os.path.getsize(part) if os.path.exists(part) else 0
        if at > size:
            os.remove(part)
            at = 0
        if at:
            tick(at)
        if at < size:
            headers = {"Range": f"bytes={at}-"} if at else {}
            with client.stream("GET", url, headers=headers, follow_redirects=True) as r:
                if r.status_code == 200 and at:              # the server does not continue: from the start
                    tick(-at)
                    at = 0
                elif r.status_code not in (200, 206):
                    raise ModelsError(f"{url}: HTTP {r.status_code}")
                with open(part, "ab" if at else "wb") as f:
                    for block in r.iter_bytes(CHUNK):
                        if should_stop is not None and should_stop():
                            raise ModelsError("stopped")
                        f.write(block)
                        tick(len(block))
        if os.path.getsize(part) == size and digest(part) == want:
            os.replace(part, target)
            return
        tick(-os.path.getsize(part))                          # not what the list names: again, once, from nothing
        os.remove(part)
    raise ModelsError(f"{url}: the file fetched is not the one this build lists (size or SHA-256 differ)")


def ensure(names: list[str] | None = None, on_progress: Callable[[int, int, str], None] | None = None,
           client=None, should_stop=None) -> list[str]:
    """Fetch what is missing of `names` (default: everything the lock lists). Returns the names
    fetched. on_progress(done_bytes, total_bytes, name) is called as the bytes arrive."""
    listed = lock()
    wanted = [n for n in (names or list(listed)) if n in listed and path(n) is None]
    if not wanted:
        return []

    if _is_offline():
        raise ModelsError(OFFLINE_MISSING_MESSAGE)

    base = base_url()
    if not base:
        raise ModelsError("the models are not on this machine and this build names no address to fetch them from "
                          "(data/models.yaml: base_url, or FREEFALL_MODELS_URL)")
    total = sum(int(m["bytes"]) for n in wanted for m in listed[n]["files"].values())
    done = [0]
    own = client is None
    if own:
        import httpx
        client = httpx.Client(timeout=httpx.Timeout(30.0, read=120.0))
    try:
        for name in wanted:
            def tick(n: int, name=name) -> None:
                done[0] += n
                if on_progress is not None:
                    on_progress(max(0, done[0]), total, name)
            for rel, meta in sorted(listed[name]["files"].items()):
                _fetch(f"{base}/{name}/{rel}", os.path.join(home(), name, *rel.split("/")), meta, client, tick, should_stop)
    finally:
        if own:
            client.close()
    return wanted


def write_lock(folders: dict[str, str], out: str) -> dict:
    """The list a build carries: for each model, its files with size and SHA-256. `folders` maps
    a model's name to the folder that holds it."""
    models = {}
    for name, folder in sorted(folders.items()):
        files = {}
        for base, _dirs, names in os.walk(folder):
            for n in sorted(names):
                if n.startswith(".") or n.endswith(".part"):
                    continue
                full = os.path.join(base, n)
                rel = os.path.relpath(full, folder).replace(os.sep, "/")
                files[rel] = {"bytes": os.path.getsize(full), "sha256": digest(full)}
        models[name] = {"files": files, "bytes": sum(f["bytes"] for f in files.values())}
    data = {"models": models}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    return data
