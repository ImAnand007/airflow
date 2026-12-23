from __future__ import annotations

import csv
import fnmatch
import os
import re
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    why: str


DIRECTORY_NAMES = (
    Rule("__pycache__", "compiled bytecode: the interpreter writes it again on first import"),
    Rule("tests", "a package's own test suite: a user never runs it"),
    Rule("test", "a package's own test module: a user never runs it"),
    Rule("docs", "the package's documentation: nothing reads it at run time"),
    Rule("include", "C headers: nothing compiles against the release"),
    Rule("pkgconfig", "pkg-config metadata: nothing builds against the release"),
    Rule("man", "manual pages: a user never reads them from inside the app"),
    Rule("idlelib", "IDLE, an editor the app never opens"),
    Rule("tkinter", "Tkinter, the Tk toolkit the app never draws with"),
    Rule("lib2to3", "the 2to3 translator, a build-time tool"),
    Rule("pydoc_data", "the documentation data pydoc renders, never read at run time"),
    Rule("ensurepip", "the bundled pip bootstrap: the release arrives already installed"),
    Rule("pip", "pip: nothing installs at run time"),
    Rule("setuptools", "setuptools: nothing builds at run time"),
    Rule("wheel", "wheel: nothing builds at run time"),
    Rule("pkg_resources", "pkg_resources, the deprecated setuptools import hook"),
    Rule("_distutils_hack", "the setuptools import hack, shipped with setuptools"),
    Rule("tcl9", "Tcl, only the Tk binding used it"),
    Rule("tcl9.0", "Tcl, only the Tk binding used it"),
    Rule("tk9.0", "Tk, the app draws no Tk window"),
    Rule("itcl4.3.8", "Itcl, a Tk add-on"),
    Rule("thread3.0.6", "the Tcl thread extension"),
)

DIRECTORY_GLOBS = (
    Rule("config-*", "the build configuration and its headers, for compiling against Python"),
    Rule("pip-*.dist-info", "the metadata of a pip that is not shipped"),
    Rule("setuptools-*.dist-info", "the metadata of a setuptools that is not shipped"),
    Rule("wheel-*.dist-info", "the metadata of a wheel that is not shipped"),
)

FILE_GLOBS = (
    Rule("*.pyc", "compiled bytecode: the interpreter writes it again on first import"),
    Rule("*.pyo", "optimised bytecode: the interpreter writes it again on first import"),
    Rule("*.h", "a C header: nothing compiles against the release"),
    Rule("*.hpp", "a C++ header: nothing compiles against the release"),
    Rule("*.cuh", "a CUDA header: nothing compiles against the release"),
    Rule("*.a", "a static library: nothing links against the release"),
    Rule("*.lib", "a static library: nothing links against the release"),
    Rule("*.la", "a libtool archive: nothing links against the release"),
    Rule("*.pc", "pkg-config metadata: nothing builds against the release"),
    Rule("libtcl*.dylib", "the Tcl library, only the Tk binding used it"),
    Rule("libtk*.dylib", "the Tk library, the app draws no Tk window"),
    Rule("_tkinter*.so", "the Tk binding: the app draws no Tk window"),
    Rule("libpython*.dylib", "the interpreter as a library: bin/python3 carries its own"),
)

FILE_NAMES = (
    Rule("EXTERNALLY-MANAGED", "the marker that turns pip away: pip is not shipped"),
    Rule(".DS_Store", "how somebody's Finder showed the folder"),
)

COMMANDS_FOLDER = "bin"
INTERPRETER_NAME = re.compile(r"python(?:3(?:\.\d+)?)?")


def _matches(name: str, rules: tuple[Rule, ...]) -> Rule | None:
    for rule in rules:
        if fnmatch.fnmatch(name, rule.name):
            return rule
    return None


def _remove(path: str) -> None:
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
        return
    shutil.rmtree(path)


def prune_tree(runtime: str) -> list[str]:
    """Remove everything the rules name under `runtime` and return the relative paths removed.

    Args:
        runtime: The folder that holds the interpreter, its packages and the core's code.

    Returns:
        The relative paths of what was removed, sorted.
    """
    removed: list[str] = []
    for base, directories, files in os.walk(runtime, topdown=True):
        for name in list(directories):
            rule = _matches(name, DIRECTORY_NAMES) or _matches(name, DIRECTORY_GLOBS)
            if rule is None:
                continue
            _remove(os.path.join(base, name))
            directories.remove(name)
            removed.append(_relative(runtime, os.path.join(base, name)))

        for name in list(files):
            rule = _matches(name, FILE_GLOBS) or _matches(name, FILE_NAMES)
            if rule is None:
                continue
            _remove(os.path.join(base, name))
            removed.append(_relative(runtime, os.path.join(base, name)))

    removed.extend(_drop_commands(runtime))
    removed.extend(_drop_stale_records(runtime))
    return sorted(removed)


def _drop_commands(runtime: str) -> list[str]:
    """The packages' command line programs: nobody runs them, and each names the folder it was installed in."""
    folder = os.path.join(runtime, COMMANDS_FOLDER)
    if not os.path.isdir(folder):
        return []

    dropped = [name for name in os.listdir(folder) if INTERPRETER_NAME.fullmatch(name) is None]
    for name in dropped:
        _remove(os.path.join(folder, name))

    return [f"{COMMANDS_FOLDER}/{name}" for name in dropped]


def _drop_stale_records(runtime: str) -> list[str]:
    """A RECORD that lists a file the prune took away would lie about the install: it goes too."""
    dropped: list[str] = []
    for base, _directories, files in os.walk(runtime):
        if not base.endswith(".dist-info"):
            continue
        for name in files:
            if name != "RECORD":
                continue
            path = os.path.join(base, name)
            if _names_a_removed_file(path, base):
                os.remove(path)
                dropped.append(_relative(runtime, path))
    return dropped


def _names_a_removed_file(record: str, folder: str) -> bool:
    try:
        with open(record, encoding="utf-8") as file:
            rows = list(csv.reader(file))
    except (OSError, UnicodeDecodeError, csv.Error):
        return False
    inside = os.path.dirname(folder)
    for row in rows:
        if not row or not row[0]:
            continue
        if not os.path.exists(os.path.join(inside, row[0])):
            return True
    return False


def _relative(runtime: str, path: str) -> str:
    return os.path.relpath(path, runtime).replace(os.sep, "/")
