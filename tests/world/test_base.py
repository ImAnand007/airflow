from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from benchmark.shippable import problems
from runtime.world.shipped import FOLDER, read_shipped

FILES = sorted(file for file in Path(FOLDER).iterdir() if file.name != ".gitkeep")


@pytest.mark.parametrize("file", FILES, ids=lambda file: file.name)
def test_every_file_that_ships_may_ship(file: Path) -> None:
    assert file.suffix == ".yaml" and problems(file.read_bytes()) == []


def test_no_two_skills_that_ship_have_the_same_name() -> None:
    names = Counter(name for file in FILES for name in read_shipped(file.read_bytes()).world.skills)

    assert [name for name, times in names.items() if times > 1] == []
