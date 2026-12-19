"""Paths the code builds by hand must exist where the repository keeps the files.

No test loads a real model, so a folder renamed under a hand-built path goes unnoticed: the
trigger's weights were looked for in a folder that no longer existed and `load()` answered None,
which only makes the product slower. These tests name the files that are in the repository.
"""
import os
import subprocess

from runtime.lang import ROOT


def test_the_trigger_finds_the_weights_the_repository_ships():
    from action import trigger
    assert os.path.exists(trigger.PATH), trigger.PATH
    assert trigger.load() is not None


def _ignored(path: str) -> bool:
    return subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", path]).returncode == 0


def test_benchmark_results_are_written_where_git_ignores_them():
    import pytest
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        pytest.skip("not a git checkout")
    from benchmark import run, tasks
    for out in (run.OUT, tasks.OUT):
        assert os.path.commonpath([out, ROOT]) == ROOT
        assert _ignored(os.path.join(out, "x.json")), out


def test_the_packages_the_app_is_built_from_exist():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_app", os.path.join(ROOT, "tools", "packaging", "build_app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert os.path.realpath(mod.ROOT) == os.path.realpath(ROOT)
    for name in mod.CODE:
        assert os.path.isdir(os.path.join(ROOT, name)), name


def test_the_builder_looks_for_the_models_it_copies(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_app", os.path.join(ROOT, "tools", "packaging", "build_app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    for name in mod.MODELS:
        (tmp_path / "models" / name).mkdir(parents=True)
    assert not [p for p in mod.problems(str(tmp_path)) if "selector" in p]
