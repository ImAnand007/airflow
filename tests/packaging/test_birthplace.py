from __future__ import annotations

from pathlib import Path

import pytest

from tools.packaging import birthplace, pruning

BUILDER = "/Users/somebody/python/cpython-3.12"


def test_the_commands_of_the_packages_are_left_out_and_the_interpreter_stays(tmp_path: Path) -> None:
    commands = tmp_path / "bin"
    commands.mkdir()
    (commands / "python3.12").write_bytes(b"the interpreter")
    (commands / "python3").symlink_to("python3.12")
    (commands / "python3-config").write_text("#!/bin/sh")
    (commands / "2to3").symlink_to("2to3-3.12")
    (commands / "a-tool").write_text(f"#!{BUILDER}/bin/python3")

    removed = pruning.prune_tree(str(tmp_path))

    assert sorted(entry.name for entry in commands.iterdir()) == ["python3", "python3.12"]
    assert {"bin/2to3", "bin/a-tool", "bin/python3-config"} <= set(removed)


def test_the_view_settings_of_finder_are_left_out(tmp_path: Path) -> None:
    (tmp_path / ".DS_Store").write_bytes(b"x")

    assert pruning.prune_tree(str(tmp_path)) == [".DS_Store"]


def test_the_interpreters_record_forgets_where_it_was_built(tmp_path: Path) -> None:
    record = tmp_path / "lib" / "_sysconfigdata__darwin_darwin.py"
    record.parent.mkdir()
    record.write_text(f'build_time_vars = {{"BINDIR": "{BUILDER}/bin"}}')

    birthplace.erase(str(tmp_path), (BUILDER,))

    assert record.read_text() == 'build_time_vars = {"BINDIR": "/install/bin"}'


def test_a_runtime_that_still_names_the_builders_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "extension.so").write_bytes(b"\x00" + BUILDER.encode() + b"\x00")

    with pytest.raises(RuntimeError, match="extension.so"):
        birthplace.erase(str(tmp_path), (BUILDER, str(tmp_path)))
