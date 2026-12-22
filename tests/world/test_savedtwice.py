from __future__ import annotations

from runtime.world.learn import learn
from runtime.world.schema import Skill, World
from runtime.actions import parse_line
from tests.world.episodes import NOTES, episode, lines, step

BOLD = Skill("bold and save", NOTES[0], tuple(map(parse_line, ('select_text "{text}"', "key cmd+b", "key cmd+s"))), ("text",), wins=1)
SAVE = Skill("save", NOTES[0], (parse_line("key cmd+s"),), wins=1)


def test_a_save_that_a_skill_already_did_is_not_a_part_of_the_request() -> None:
    known = World(skills={skill.name: skill for skill in (BOLD, SAVE)})
    done = episode("put the word cheese in bold and save the letter", step('select_text "cheese"', NOTES),
                   step("key cmd+b", NOTES), step("key cmd+s", NOTES), step("key cmd+s", NOTES),
                   ran=('run "bold and save" "cheese"', 'run "save"'))

    world, _ = learn(known, done)

    (request,) = world.requests
    assert request.ask == "put the word {text} in bold and save the letter"
    assert lines(request.lines) == ['run "bold and save" "{text}"']


def test_a_save_by_itself_is_still_what_a_request_does() -> None:
    world, _ = learn(World(skills={"save": SAVE}), episode("save the letter", step("key cmd+s", NOTES), ran=('run "save"',)))

    assert [lines(request.lines) for request in world.requests] == [['run "save"']]
