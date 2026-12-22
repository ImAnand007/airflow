from __future__ import annotations

import pytest

from runtime.world.codec import decode, encode
from runtime.world.learn import learn
from runtime.world.schema import Episode, World
from tests.world.episodes import FINDER, episode, lines, step


@pytest.mark.parametrize("name", ["report.txt", "Holidays"])
def test_a_command_that_quotes_the_file_in_its_name_is_the_same_one_for_another_file(name: str) -> None:
    def compressed(file: str) -> Episode:
        return episode(f"compress the file {file}", step(f'press row "{file}"'), step('menu menubutton "Action"'),
                       step(f'press menuitem "Compress “{file}”"', FINDER, f'row "{file}.zip"'))

    world, _ = learn(World(), compressed(name))
    world, created = learn(world, compressed("plan b.txt"))

    (skill,), (request,) = world.skills.values(), world.requests
    assert not created and skill.wins == 2 and skill.parameters == ("row",)
    assert lines(skill.steps)[-1] == 'press menuitem "Compress “{row}”"'
    assert request.ask.startswith("compress the file {")
    assert name not in str(encode(world)) and decode(encode(world)) == (world, True)


def test_a_name_that_the_app_itself_quotes_stays_as_it_is() -> None:
    world, _ = learn(World(), episode("turn on the voice assistant", step('press switch "Listen for “Hello”"')))

    assert lines(next(iter(world.skills.values())).steps) == ['press switch "Listen for “Hello”"']
