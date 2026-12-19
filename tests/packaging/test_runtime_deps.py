"""The app's environment carries the runtime packages and nothing else."""
import importlib.metadata
import importlib.util
import os

import pytest


def load():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(root, "tools", "packaging", "build_app.py")
    spec = importlib.util.spec_from_file_location("build_app", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeMetadata:
    """A metadata source backed by a small graph of requirement lines."""

    def __init__(self, graph):
        self.graph = graph

    def requires(self, name):
        if name not in self.graph:
            raise importlib.metadata.PackageNotFoundError(name)
        return self.graph[name]


def test_the_runtime_packages_are_the_default_dependencies(tmp_path):
    b = load()
    path = tmp_path / "pyproject.toml"
    path.write_text(
        "[project]\ndependencies = [\"alpha>=1\", \"beta[extra]; sys_platform == 'darwin'\"]\n"
        "[dependency-groups]\ntrain = [\"peft\"]\n")

    assert b.read_project_dependencies(str(path)) == ["alpha>=1", "beta[extra]; sys_platform == 'darwin'"]


def test_the_closure_keeps_a_runtime_package_and_the_package_it_requires():
    b = load()
    metadata = FakeMetadata({"alpha": ["beta>=1"], "beta": []})

    assert b.runtime_closure(["alpha"], metadata.requires) == ["alpha", "beta"]


def test_the_closure_leaves_out_a_package_only_the_benchmarks_or_training_use():
    b = load()
    metadata = FakeMetadata({"alpha": [], "devtool": []})

    assert b.runtime_closure(["alpha"], metadata.requires) == ["alpha"]


def test_the_closure_follows_a_cycle_once():
    b = load()
    metadata = FakeMetadata({"alpha": ["beta>=1"], "beta": ["alpha>=1"]})

    assert b.runtime_closure(["alpha"], metadata.requires) == ["alpha", "beta"]


def test_a_dependency_whose_marker_does_not_apply_here_is_not_needed():
    b = load()
    metadata = FakeMetadata({"alpha": ["winonly; sys_platform == 'win32'"]})

    assert b.runtime_closure(["alpha"], metadata.requires) == ["alpha"]


def test_a_dependency_of_an_extra_that_is_not_requested_is_left_out():
    b = load()
    metadata = FakeMetadata({"alpha": ["extratool; extra == 'unused'"]})

    assert b.runtime_closure(["alpha"], metadata.requires) == ["alpha"]


def test_a_dependency_of_an_extra_that_is_requested_is_kept():
    b = load()
    metadata = FakeMetadata({"alpha": ["gamma; extra == 'extras'"], "gamma": []})

    assert b.runtime_closure(["alpha[extras]"], metadata.requires) == ["alpha", "gamma"]


def test_a_runtime_package_that_is_not_installed_is_an_error_that_names_it():
    b = load()
    metadata = FakeMetadata({"alpha": ["missing>=1"]})

    with pytest.raises(importlib.metadata.PackageNotFoundError, match="missing"):
        b.runtime_closure(["alpha"], metadata.requires)


def test_the_requirement_lines_keep_the_frozen_versions():
    b = load()
    freeze = "alpha==1.2.3\nbeta==4.5.6\ndelta==0.0.1\ndevtool==9.9.9\ngamma==7.7.7\n"

    assert b.frozen_requirement_lines(freeze, ["gamma", "alpha", "beta", "delta"]) == (
        "alpha==1.2.3\nbeta==4.5.6\ndelta==0.0.1\ngamma==7.7.7\n")


def test_a_freeze_line_of_an_editable_install_is_left_out():
    b = load()
    freeze = "-e file:///tmp/che\nfreefall==0.2.0 @ file:///tmp/che\nalpha==1.2.3\n"

    assert b.frozen_requirement_lines(freeze, ["alpha"]) == "alpha==1.2.3\n"


def test_a_runtime_package_with_no_frozen_line_is_an_error_that_names_it():
    b = load()

    with pytest.raises(importlib.metadata.PackageNotFoundError, match="alpha"):
        b.frozen_requirement_lines("beta==1\n", ["alpha"])
