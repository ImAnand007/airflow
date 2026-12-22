from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.world import codec, limits
from runtime.world.match import known
from runtime.world.schema import App, Request, Skill, World
from runtime.world.share import bundle_of, exported, merged
from tests.world.mac import Mac, perform, screen

FINDER, NOTES = "com.apple.finder", "com.apple.Notes"


def skill(name: str, *steps: str, app: str = FINDER, wins: int = 0, **fields) -> Skill:
    return Skill(name, app, tuple(replace(parse_line(step), raw="") for step in steps), wins=wins, **fields)


def request(ask: str, *lines: str, wins: int = 0) -> Request:
    return Request(ask, "en", tuple(replace(parse_line(line), raw="") for line in lines), wins)


def world(*skills: Skill, requests: tuple[Request, ...] = (), apps: tuple[App, ...] = ()) -> World:
    return World({app.bundle: app for app in apps}, {one.name: one for one in skills}, requests)


FOLDER = skill("create folder", "key cmd+shift+n", 'type textfield "Name" "{name}"', parameters=("name",))
NOTE = skill("write note", "key cmd+n", 'type "{text}"', app=NOTES, parameters=("text",))
NEW_FOLDER = request("create a folder named {name}", 'run "create folder" "{name}"')
NEW_NOTE = request("write a note about {text}", 'open_app "Notes"', 'run "write note" "{text}"')
SHARED = world(FOLDER, NOTE, requests=(NEW_FOLDER, NEW_NOTE), apps=(App(FINDER, "Finder"), App(NOTES, "Notes")))


def test_only_skills_that_worked_and_still_do_are_shared() -> None:
    broken = skill("broke", "key cmd+2", wins=1, losses=2)
    told = world(replace(FOLDER, wins=4), skill("never ran", "key cmd+1"), broken,
                 requests=(NEW_FOLDER, request("break {it}", 'run "broke"')))

    shared = exported(told)

    assert shared == world(FOLDER, requests=(NEW_FOLDER,))


def test_one_app_is_shared_with_its_own_skills_requests_and_map() -> None:
    both = request("file a note about {text}", 'run "write note" "{text}"', 'run "create folder" "{text}"')
    opening = request("open my two apps", 'open_app "Notes"', 'open_app "Finder"')
    told = replace(SHARED, skills={name: replace(one, wins=1) for name, one in SHARED.skills.items()},
                   requests=(*SHARED.requests, both, opening))

    assert exported(told, NOTES) == world(NOTE, requests=(NEW_NOTE,), apps=(App(NOTES, "Notes"),))
    assert exported(told).requests == (NEW_FOLDER, NEW_NOTE, both, opening)


@pytest.mark.parametrize("said", ["Notes", "notes", NOTES, "com.apple.notes"])
def test_an_app_is_named_by_its_name_or_its_bundle_id(said: str) -> None:
    assert bundle_of(said, SHARED) == NOTES


def test_an_app_nobody_knows_or_a_name_of_two_is_refused() -> None:
    twins = world(apps=(App("com.one", "Editor"), App("com.two", "Editor")))

    for said, told in (("Mail", SHARED), ("Editor", twins)):
        with pytest.raises(ValueError):
            bundle_of(said, told)


def test_a_shared_request_runs_at_once_where_nothing_was_known() -> None:
    received = merged(World(), SHARED)

    lines = known(received, "create a folder named Taxes", "en", FINDER)

    assert received == SHARED
    assert [line.line() for line in lines] == ['run "create folder" "Taxes"']


def test_a_shared_skill_is_retired_after_failing_twice_whatever_record_its_file_claims() -> None:
    received = merged(World(), world(replace(FOLDER, wins=9000))).skills["create folder"]

    assert received.is_trusted and received.scored(False).is_trusted
    assert not received.scored(False).scored(False).is_trusted


def test_a_place_nobody_says_is_not_taken_from_a_file_that_says_it_worked() -> None:
    placed = request("create a folder in there", 'run "create folder" "Taxes"', wins=9)

    assert merged(World(), world(FOLDER, requests=(placed,))).requests == ()


def test_taking_the_same_file_twice_changes_nothing() -> None:
    mine = world(skill("create folder", "key cmd+n"), requests=(request("make it {so}", 'run "create folder"'),))
    once = merged(mine, SHARED)

    assert merged(once, SHARED) == once


def test_a_different_skill_with_a_taken_name_gets_a_number_wherever_it_is_named() -> None:
    mine = world(skill("create folder", "key cmd+n", wins=5))

    received = merged(mine, SHARED)

    assert received.skills["create folder"] == mine.skills["create folder"]
    assert received.skills["create folder_2"] == replace(FOLDER, name="create folder_2")
    assert [line.line() for line in received.requests[0].lines] == ['run "create folder_2" "{name}"']
    assert codec.decode(codec.encode(received)) == (received, True)


def test_a_skill_with_the_steps_of_a_known_one_is_that_one_with_its_values_in_its_own_order() -> None:
    steps = ('type textfield "From" "{%s}"', 'type textfield "To" "{%s}"')
    mine = skill("plan trip", *(step % name for step, name in zip(steps, ("origin", "goal"))), wins=3,
                 parameters=("goal", "origin"))
    theirs = skill("book", *(step % name for step, name in zip(steps, ("a", "b"))), parameters=("a", "b"))
    asked = request("book from {x} to {y}", 'run "book" "{x}" "{y}"')

    received = merged(world(mine), world(theirs, requests=(asked,)))

    assert received.skills == {"plan trip": mine}
    assert [line.line() for line in received.requests[0].lines] == ['run "plan trip" "{y}" "{x}"']


def test_turning_something_on_is_not_taken_for_turning_it_off() -> None:
    off = skill("mute", 'press checkbox "{one}"', parameters=("one",), expects=('checkbox "{one}" off',))
    on = skill("unmute", 'press checkbox "{it}"', parameters=("it",), expects=('checkbox "{it}" on',))

    assert list(merged(world(off), world(on)).skills) == ["mute", "unmute"]


@pytest.mark.parametrize("mine", [
    "create a folder named {name}", "make me a folder called {title}, please", "create a folder {phrase}",
    "create a folder named {number}",
])
def test_a_request_that_a_known_one_would_also_answer_to_is_left_out(mine: str) -> None:
    hole = mine[mine.index("{"):mine.index("}") + 1]
    own = request(mine, f'run "mine" "{hole}"', wins=1)
    told = world(skill("mine", 'type "{it}"', parameters=("it",), wins=1), requests=(own,))

    received = merged(told, SHARED)

    assert received.requests == (own, NEW_NOTE)


def test_the_same_words_for_another_app_in_front_are_another_request() -> None:
    own = request("create a folder named {name}", 'run "mine" "{name}"', wins=1)
    told = world(skill("mine", 'type "{it}"', app=NOTES, parameters=("it",), wins=1), requests=(own,))

    assert merged(told, SHARED).requests == (own, NEW_FOLDER, NEW_NOTE)


def test_nothing_known_makes_room_for_what_is_shared() -> None:
    skills = [skill(f"old {number}", f"key cmd+f{number}", losses=1) for number in range(limits.MAX_SKILLS_PER_APP)]
    requests = tuple(request(f"do thing {number}", 'run "old 0"') for number in range(limits.MAX_REQUESTS - 1))

    received = merged(world(*skills, requests=requests), SHARED)

    assert list(received.skills) == [*(one.name for one in skills), "write note"]
    assert received.requests == (*requests, NEW_NOTE)
    assert codec.decode(codec.encode(received)) == (received, True)


def test_a_full_map_keeps_what_was_known() -> None:
    lines = [f"key cmd+f{number}" for number in range(limits.MAX_EFFECTS_PER_APP)]
    mine = App(FINDER, "Files", dict.fromkeys(lines, ('button "Mine"',)),
               {f"Mine > {line}": "cmd+m" for line in lines[:limits.MAX_COMMANDS_PER_APP]})
    theirs = App(FINDER, "Finder", {lines[0]: ('button "Theirs"',), "key cmd+t": ('button "Theirs"',)},
                 {f"Mine > {lines[0]}": "cmd+t", "Theirs > New": "cmd+t"})

    received, _ = codec.decode(codec.encode(merged(world(apps=(mine,)), world(apps=(theirs,)))))

    assert received.apps[FINDER] == mine


def test_a_map_takes_what_was_not_known() -> None:
    theirs = App(NOTES, "Notes", {"key cmd+n": ('textarea "Body"',)}, {"File > New": "cmd+n"})

    assert merged(world(apps=(App(NOTES, ""),)), world(apps=(theirs,))).apps[NOTES] == theirs


def test_a_risk_that_only_the_screen_shows_is_refused_when_a_shared_skill_runs() -> None:
    received = merged(World(), world(skill("press it", 'press button "{name}"', parameters=("name",))))
    mac = Mac(screen('button "Delete"'))

    outcome = perform(mac, 'run "press it" "Delete"', *received.skills.values())

    assert outcome.result.risk == "delete" and not outcome.result.ok
    assert mac.ran == []
