"""Build the agent as an app you open from Finder or Spotlight.

    python tools/packaging/build_app.py            # then: open ~/Applications/Freefall.app

Two things are made:

- `~/Library/Application Support/Freefall/runtime/`: a copy of the code, its data and the models,
  and a Python environment of its own with the packages the running app imports and nothing else.
  The models are copied as APFS clones and the packages are linked from uv's cache, so this takes
  seconds and almost no extra disk.
- `~/Applications/Freefall.app`: a small signed launcher that starts the menu bar app from that
  runtime.

Why not run the project where it is: a project folder usually lives under Documents, Desktop
or Downloads, and macOS does not let an app read those without one more permission (the first
build did exactly that and died reading its own environment). Application Support has no such
gate. Why a launcher and not Python itself as the app: the launcher (tools/packaging/launcher.c, a
small compiled program: a shell script was tried first and macOS then saw /bin/sh, not Freefall)
runs Python as its child, so macOS holds the app responsible for what Python does, and
Accessibility, Input Monitoring, Microphone, Screen Recording and Automation are asked for
and remembered as "Freefall".

Run it again after the code or the models change: the runtime is replaced, the environment is
rebuilt only when the list of packages changed. Logs: ~/Library/Logs/Freefall/.

A build from before the rename (`~/Applications/Che.app`, its runtime in `Application Support/che`
and its logs in `~/Library/Logs/che`) is left where it is: nothing here moves or deletes it.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
import plistlib
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from runtime import environment, version

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = os.path.expanduser("~")
RUNTIME = os.path.join(HOME, "Library", "Application Support", "Freefall", "runtime")
APP = os.path.join(HOME, "Applications", "Freefall.app")
VERSION = version.CORE_VERSION
CODE = ("runtime", "action", "transcription", "desktop", "vendor")
CODE_FOLDER = "freefall"
MODELS = ("selector", "prefilter")
# data/ without what is only for training and evaluation (and may hold the owner's screens)
DATA_SKIP = {"screens", "train", "public", "eval", "public.staging"}

INFO = {
    "CFBundleName": "Freefall",
    "CFBundleDisplayName": "Freefall",
    "CFBundleIdentifier": "app.freefall.launcher",     # the Mac client is app.freefall.mac, a different app
    "CFBundleExecutable": "freefall",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": VERSION,
    "CFBundleVersion": VERSION,
    "LSMinimumSystemVersion": "14.0",
    "LSUIElement": True,                       # lives in the menu bar: no Dock icon, no menu of its own
    "NSHighResolutionCapable": True,
    "NSMicrophoneUsageDescription": "Freefall listens to what you ask it to do. The audio is transcribed on this Mac, and goes to your provider only in a live conversation.",
    "NSAppleEventsUsageDescription": "Freefall asks your browser to go to the page you name, in the tab that is open.",
    "NSSpeechRecognitionUsageDescription": "Freefall transcribes your voice on this Mac.",
}


def problems(root: str = ROOT) -> list[str]:
    """What would keep the built app from working, said before building it."""
    out = []
    if not os.path.exists(os.path.join(root, ".venv", "bin", "python")):
        out.append("no Python environment in .venv")
    if not os.path.isdir(os.path.join(root, "models", "selector")):
        out.append("the trained selector is not in models/selector (the untrained base model would be used)")
    return out


def light_problems(root: str = ROOT) -> str:
    """Why an app without its models could never get them, or "" when it can."""
    import json

    import yaml
    try:
        with open(os.path.join(root, "data", "models.lock.json"), encoding="utf-8") as f:
            listed = (json.load(f).get("models") or {})
    except (OSError, ValueError):
        listed = {}
    if not all(name in listed for name in MODELS):
        return "data/models.lock.json does not list the models (run tools/scripts/pack_models.py)"
    try:
        with open(os.path.join(root, "data", "models.yaml"), encoding="utf-8") as f:
            base = str((yaml.safe_load(f) or {}).get("base_url") or "")
    except OSError:
        base = ""
    if not base and not environment.variable("MODELS_URL"):
        return "data/models.yaml names no address to fetch the models from (base_url)"
    return ""


def copy_runtime(root: str, runtime: str, models: bool = True) -> str:
    """The code, the data the agent reads and the models, in `runtime/freefall`. models=False is the
    light build: the app carries the list of its models (data/models.lock.json) and fetches them
    the first time it starts (runtime/models.py)."""
    dest = os.path.join(runtime, CODE_FOLDER)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in CODE:
        shutil.copytree(os.path.join(root, name), os.path.join(dest, name), ignore=skip)
    os.makedirs(os.path.join(dest, "data"))
    for entry in sorted(os.listdir(os.path.join(root, "data"))):
        if entry in DATA_SKIP or entry.startswith("."):
            continue
        src = os.path.join(root, "data", entry)
        (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(dest, "data", entry))
    if not models:
        return dest
    os.makedirs(os.path.join(dest, "models"))
    for name in MODELS:
        packed = os.path.join(root, "dist", "models", name)      # tools/scripts/pack_models.py: the lighter files
        src = packed if os.path.isdir(packed) else os.path.join(root, "models", name)
        if os.path.isdir(src):
            target = os.path.join(dest, "models", name)
            if sys.platform == "darwin":
                # -c: an APFS clone, instant and without using the disk twice
                subprocess.run(["/bin/cp", "-Rc", src, target], check=True)
            else:
                shutil.copytree(src, target)
    return dest


def read_project_dependencies(pyproject_path: str) -> list[str]:
    """The packages the running app imports: the project's default dependencies.

    The packages only training, benchmarks and tests use live in optional groups, so they are
    not returned and the app's environment does not carry them.

    Args:
        pyproject_path: Path of the project's `pyproject.toml`.

    Returns:
        The requirement strings under `[project] dependencies`.
    """
    with open(pyproject_path, "rb") as file:
        document = tomllib.load(file)
    return list(document["project"]["dependencies"])


class _Worklist:
    def __init__(self) -> None:
        self.requested: dict[str, set[str]] = {}
        self.queue: list[str] = []

    def add(self, requirement: Requirement, extras_of_parent: frozenset[str]) -> None:
        if not _applies(requirement, extras_of_parent):
            return
        name = canonicalize_name(requirement.name)
        if name not in self.requested:
            self.requested[name] = set(requirement.extras)
            self.queue.append(name)
            return
        if requirement.extras <= self.requested[name]:
            return
        self.requested[name] |= requirement.extras
        self.queue.append(name)


def runtime_closure(root_requirements: Sequence[str],
                    requires: Callable[[str], list[str] | None]) -> list[str]:
    """The runtime packages and everything they require, transitively.

    A line is kept when its environment marker holds here and, for a line that needs an extra,
    when that extra was asked for. A cycle in the graph is followed only once per package.

    Args:
        root_requirements: Requirement strings of what the running app imports.
        requires: Reads a distribution's requirement lines; raises `PackageNotFoundError` when
            the distribution is not installed.

    Returns:
        The sorted canonical names of the closure, roots included.

    Raises:
        PackageNotFoundError: A package the closure needs is not installed.
    """
    worklist = _Worklist()
    for line in root_requirements:
        worklist.add(Requirement(line), frozenset())
    while worklist.queue:
        name = worklist.queue.pop()
        for line in _requirement_lines(requires, name):
            worklist.add(Requirement(line), frozenset(worklist.requested[name]))
    return sorted(worklist.requested)


def _applies(requirement: Requirement, extras: frozenset[str]) -> bool:
    if requirement.marker is None:
        return True
    active = extras or {""}
    return any(requirement.marker.evaluate({"extra": extra}) for extra in active)


def _requirement_lines(requires: Callable[[str], list[str] | None], name: str) -> list[str]:
    try:
        return requires(name) or []
    except importlib.metadata.PackageNotFoundError:
        raise importlib.metadata.PackageNotFoundError(f"the runtime package {name} is not installed") from None


def frozen_requirement_lines(freeze: str, names: Sequence[str]) -> str:
    """The freeze lines for `names`, carrying the versions the freeze pinned.

    Args:
        freeze: The text of `uv pip freeze`.
        names: Canonical distribution names the app needs.

    Returns:
        The matching lines, one per name, sorted by name.

    Raises:
        PackageNotFoundError: A name has no line in the freeze.
    """
    lines: dict[str, str] = {}
    for line in freeze.splitlines():
        if not line or line.startswith("-e") or " @ file://" in line:
            continue
        lines[canonicalize_name(line.split("==", 1)[0])] = line
    ordered = sorted(names)
    missing = [name for name in ordered if name not in lines]
    if missing:
        raise importlib.metadata.PackageNotFoundError(
            f"the runtime packages {', '.join(missing)} are not in the frozen environment")
    return "\n".join(lines[name] for name in ordered) + "\n"


def build_venv(root: str, runtime: str, run=subprocess.run) -> bool:
    """An environment with the packages the app imports. Rebuilt only when their list changed."""
    venv = os.path.join(runtime, "venv")
    freeze = run(["uv", "pip", "freeze", "--python", os.path.join(root, ".venv", "bin", "python")], capture_output=True, text=True).stdout
    roots = read_project_dependencies(os.path.join(root, "pyproject.toml"))
    names = runtime_closure(roots, importlib.metadata.requires)
    wanted = frozen_requirement_lines(freeze, names)
    mark = os.path.join(venv, ".packages")
    digest = hashlib.sha256(wanted.encode()).hexdigest()
    if os.path.exists(mark) and open(mark).read() == digest and os.path.exists(os.path.join(venv, "bin", "python")):
        return True
    if os.path.isdir(venv):
        shutil.rmtree(venv)
    version = "{}.{}".format(*sys.version_info[:2])
    if run(["uv", "venv", "--python", version, venv], capture_output=True, text=True).returncode != 0:
        return False
    req = os.path.join(runtime, "requirements.txt")
    with open(req, "w", encoding="utf-8") as f:
        f.write(wanted)
    r = run(["uv", "pip", "install", "--python", os.path.join(venv, "bin", "python"), "-r", req], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-800:], file=sys.stderr)
        return False
    with open(mark, "w") as f:
        f.write(digest)
    return True


def compile_launcher(out: str, run=subprocess.run) -> bool:
    """The app's own executable (tools/packaging/launcher.c), built with the system compiler."""
    src = os.path.join(ROOT, "tools", "packaging", "launcher.c")
    r = run(["/usr/bin/xcrun", "clang", "-O2", "-arch", "arm64", "-o", out, src], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-600:], file=sys.stderr)
    return r.returncode == 0


def digest_of(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def build_app(app: str, launcher: str) -> tuple[str, bool]:
    """Put the bundle together around a compiled launcher. Returns (app, changed).

    macOS ties the permissions it granted to the app's signature, and an ad-hoc signature is the
    hash of what is inside: a bundle that is rebuilt identical keeps its permissions, one that
    differs loses them. So when the launcher and the property list are the ones already there,
    nothing is touched."""
    macos = os.path.join(app, "Contents", "MacOS")
    exe = os.path.join(macos, INFO["CFBundleExecutable"])
    plist = os.path.join(app, "Contents", "Info.plist")
    # Signing rewrites the executable, so the bundle's copy never equals a fresh build: what is
    # compared is the hash of the launcher as it was compiled, kept in a note beside the runtime.
    stamp = launcher + ".built"
    if os.path.exists(exe) and os.path.exists(plist) and os.path.exists(stamp):
        with open(plist, "rb") as f:
            same_info = plistlib.load(f) == INFO
        if same_info and open(stamp).read() == digest_of(launcher):
            return app, False
    if os.path.isdir(app):
        shutil.rmtree(app)
    os.makedirs(macos)
    os.makedirs(os.path.join(app, "Contents", "Resources"))
    with open(plist, "wb") as f:
        plistlib.dump(INFO, f)
    shutil.copy2(launcher, exe)
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    with open(stamp, "w") as f:
        f.write(digest_of(launcher))
    return app, True


def sign(app: str) -> bool:
    """An ad-hoc signature: without one, macOS forgets the permissions each time the app changes."""
    r = subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], capture_output=True, text=True)
    return r.returncode == 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python tools/packaging/build_app.py")
    ap.add_argument("--app", default=APP)
    ap.add_argument("--runtime", default=RUNTIME)
    ap.add_argument("--light", action="store_true",
                    help="do not put the models in the app: it fetches them the first time it starts")
    a = ap.parse_args(argv)
    if a.light:
        why = light_problems(ROOT)
        if why:
            print("a light build is not possible:", why, file=sys.stderr)
            return 1
    for p in problems():
        print("warning:", p, file=sys.stderr)
    os.makedirs(a.runtime, exist_ok=True)
    dest = copy_runtime(ROOT, a.runtime, models=not a.light)
    print(f"runtime  {dest}")
    try:
        built = build_venv(ROOT, a.runtime)
    except importlib.metadata.PackageNotFoundError as error:
        print("the Python environment could not be built:", error, file=sys.stderr)
        return 1
    if not built:
        print("the Python environment could not be built", file=sys.stderr)
        return 1
    print(f"packages {os.path.join(a.runtime, 'venv')}")
    launcher = os.path.join(a.runtime, "launcher")
    if not compile_launcher(launcher):
        print("the launcher could not be compiled (the Xcode command line tools are needed)", file=sys.stderr)
        return 1
    app, changed = build_app(a.app, launcher)
    if not changed:
        print(f"app      {app}   (unchanged: its permissions are kept)")
    else:
        print(f"app      {app}" + ("" if sign(app) else "   (not signed: codesign failed)"))
        print("         the app is new to macOS: it will ask for its permissions again")
    print(f"open it with:  open {app!r}      log: ~/Library/Logs/Freefall/freefall.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
