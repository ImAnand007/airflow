"""The harness's scratch folder: a dedicated folder directly in the user's home, emptied before a
run and removed afterwards. No real folder is touched here: `home` is a temporary directory.
"""
from __future__ import annotations

import os

from benchmark import sandbox


def test_the_sandbox_is_a_dedicated_folder_directly_in_the_home(tmp_path):
    home = str(tmp_path)

    folder = sandbox.sandbox_folder(home)

    assert folder == os.path.join(home, sandbox.NAME)
    assert os.path.dirname(folder) == home


def test_the_default_sandbox_sits_in_the_users_home():
    home = os.path.expanduser("~")

    assert sandbox.sandbox_folder() == os.path.join(home, sandbox.NAME)
    assert sandbox.SANDBOX == sandbox.sandbox_folder()


def test_creating_the_sandbox_empties_it_and_seeds_the_files(tmp_path):
    home = str(tmp_path)
    folder = sandbox.sandbox_folder(home)
    os.makedirs(folder)
    with open(os.path.join(folder, "left-over.txt"), "w", encoding="utf-8") as file:
        file.write("old")

    created = sandbox.create_sandbox(home)

    assert created == folder
    assert not os.path.exists(os.path.join(folder, "left-over.txt"))
    for name in sandbox.SEED_FILES:
        assert os.path.isfile(os.path.join(folder, name))


def test_removing_the_sandbox_leaves_nothing_behind(tmp_path):
    home = str(tmp_path)
    folder = sandbox.create_sandbox(home)

    sandbox.remove_sandbox(home)

    assert not os.path.exists(folder)
    assert os.path.isdir(home)


def test_removing_a_sandbox_that_does_not_exist_is_harmless(tmp_path):
    sandbox.remove_sandbox(str(tmp_path))

    assert os.path.isdir(str(tmp_path))
