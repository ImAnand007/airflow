from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from runtime.world import store
from runtime.world.course import Course
from runtime.world.match import known, known_prefix
from runtime.world.schema import Request

from .desk import LEARNING, NAMING, NOTES, Desk, DeskSession, Planner
from .test_match import ENGLISH, FINDER, NEW_FOLDER, ask, world
from .test_session import world_file as world_file

TEXT = ask("escribí la nota {text}", 'run "create folder" "{text}"')
SAYING = ask("hacé un cartel que diga {body}", 'run "create folder" "{body}"')
ENGLISH_TEXT = ask("write the note {text}", 'run "create folder" "{text}"', lang="en")
ENGLISH_SAYING = ask("make a card that says {body}", 'run "create folder" "{body}"', lang="en")


def first_part(transcript: str, *requests: Request, lang: str = "es") -> list[str] | None:
    assert known(world(*requests), transcript, lang, FINDER) is None

    found = known_prefix(world(*requests), transcript, lang, FINDER)
    return None if found is None else [line.line() for line in found[1]]


@pytest.mark.parametrize("transcript", [
    "creá una carpeta llamada Viajes y abrí Safari", "Creá una carpeta llamada Viajes y después abrime los ajustes.",
    "¿Me podés crear una carpeta que se llame Viajes, y luego mostrarme la barra lateral?",
    "crear una carpeta llamada Viajes y escribime una nota que diga hola, guardala ahí",
])
def test_the_known_first_part_of_a_longer_request_is_found(transcript: str) -> None:
    assert first_part(transcript, NEW_FOLDER) == ['run "create folder" "Viajes"']


@pytest.mark.parametrize("transcript", [
    "create a folder named Trips and open Safari", "Create a folder named Trips, and then show me the sidebar.",
    "can you make a folder called Trips then please open Safari",
    "make a folder called Trips and write a note that says call them from there",
])
def test_the_known_first_part_of_a_longer_english_request_is_found(transcript: str) -> None:
    assert first_part(transcript, ENGLISH, lang="en") == ['run "create folder" "Trips"']


def test_the_longest_known_part_is_taken() -> None:
    longer = ask("create a folder named {name} and open Notes", 'run "create folder" "{name}"', 'open_app "Notes"', lang="en")

    assert first_part("create a folder named Trips and open Notes and search for flights", ENGLISH, longer, lang="en") == [
        'run "create folder" "Trips"', 'open_app "Notes"']


@pytest.mark.parametrize("transcript, requests, lang", [
    ("hacé un cartel que diga Leche y abrí la puerta", (SAYING,), "es"),
    ("escribí la nota Leche y abrí la puerta", (TEXT,), "es"),
    ("escribí la nota Leche, y abrí la puerta", (TEXT,), "es"),
    ("creá una carpeta llamada «Viajes y abrí» y Fotos", (NEW_FOLDER,), "es"),
    ("creá una carpeta llamada «Viajes y abrí la puerta", (NEW_FOLDER,), "es"),
    ("make a card that says Milk and open the door", (ENGLISH_SAYING,), "en"),
    ("write the note Milk and open the door", (ENGLISH_TEXT,), "en"),
    ("write the note Milk, then open the door", (ENGLISH_TEXT,), "en"),
    ('create a folder named "Trips and open', (ENGLISH,), "en"),
    ('create a folder named "Trips and open the door" in Notes', (ENGLISH,), "en"),
])
def test_a_dictated_or_quoted_text_is_never_cut(transcript: str, requests: tuple[Request, ...], lang: str) -> None:
    assert first_part(transcript, *requests, lang=lang) is None


@pytest.mark.parametrize("transcript, request_said, lang", [
    ("creá una carpeta llamada crear y copiar pruebas", NEW_FOLDER, "es"),
    ("creá una carpeta llamada Buscar y Reemplazar", NEW_FOLDER, "es"),
    ("creá una carpeta llamada Cortar y Copiar", NEW_FOLDER, "es"),
    ("create a folder named read and write permissions", ENGLISH, "en"),
    ("create a folder named Cut and Paste", ENGLISH, "en"),
])
def test_a_name_that_may_go_on_after_the_joining_word_is_not_cut(transcript: str, request_said: Request, lang: str) -> None:
    assert first_part(transcript, request_said, lang=lang) is None


@pytest.mark.parametrize("transcript, name", [
    ("creá una carpeta llamada viajes, y abrí Safari", "viajes"), ("creá una carpeta llamada «viajes» y abrí Safari", "viajes"),
    ("creá una carpeta llamada 2026 y abrí Safari", "2026")])
def test_a_plain_name_ends_at_a_pause_or_a_quotation_mark(transcript: str, name: str) -> None:
    numbered = ask("creá una carpeta llamada {number}", 'run "create folder" "{number}"')

    assert first_part(transcript, NEW_FOLDER, numbered) == [f'run "create folder" "{name}"']


@pytest.mark.parametrize("rest", [
    "Fotos", "otra llamada Fotos", "las fotos en Documentos",                 # no verb
    "no abras Safari", "abrí Safari, nunca Notas",                        # a negation
    "guardala en Documentos", "abrila", "abrí Safari y ponela en Documentos", "mostrame eso", "abrí esta ventana",
    "hacelo en Notas", "mandásela a Ana", "abrí Safari si existe", "abrí Safari antes",
    "haceme una carpeta llamada Fotos en Documentos",                         # its place may be meant for both
])
def test_a_rest_that_says_something_about_the_first_part_is_planned_with_it(rest: str) -> None:
    assert first_part(f"creá una carpeta llamada Viajes y {rest}", NEW_FOLDER) is None


@pytest.mark.parametrize("rest", [
    "Photos", "another one named Photos", "the photos in Documents",
    "don't open Safari", "open Safari, not Notes",
    "open it", "put it in Documents", "open Safari and move it there", "show me that", "close this window",
    "do the same in Notes", "open Safari if it exists", "open Safari before",
    "make a folder called Photos in Documents",
])
def test_an_english_rest_that_says_something_about_the_first_part_is_planned_with_it(rest: str) -> None:
    assert first_part(f"create a folder named Trips and {rest}", ENGLISH, lang="en") is None


def test_a_part_or_a_sentence_with_two_readings_is_planned() -> None:
    other = ask("creá una carpeta {kind} Fotos", 'run "create folder" "{kind}"')
    whole = [ask("creá una carpeta llamada {name} y abrí Safari", 'run "create folder" "{name}"'),
             ask("creá una carpeta llamada Fotos y abrí {name}", 'run "create folder" "{name}"')]

    assert first_part("creá una carpeta llamada Fotos y abrí Safari", NEW_FOLDER, other) is None
    assert first_part("creá una carpeta llamada Fotos y abrí Safari", NEW_FOLDER, *whole) is None
    assert first_part("creá una carpeta llamada Fotos y abrí Safari y mostrame Descargas", NEW_FOLDER, *whole) is None


def test_a_language_that_does_not_list_what_points_back_is_not_cut() -> None:
    french = ask("crée un dossier nommé {name}", 'run "create folder" "{name}"', lang="fr")

    assert first_part("crée un dossier nommé Voyages et ouvre Safari", french, lang="fr") is None


class SidebarDesk(Desk):
    """Notes with a button more, which shows a sidebar."""

    has_sidebar = False

    def screen(self) -> Snapshot:
        shown = super().screen()
        if self.app is NOTES:
            shown.add([Element(0, "AXButton", "button", "Show sidebar", handle="sidebar")])
            shown.add([Element(0, "AXTab", "tab", "Archive", handle="archive")] if self.has_sidebar else [])
        return shown

    def run(self, action, snap, lang: str, wait: bool = True) -> Result:
        element = snap.get(action.target) if snap is not None and action.target is not None else None
        if element is None or element.handle != "sidebar":
            return super().run(action, snap, lang, wait)
        self.ran.append(action.line())
        self.has_sidebar = True
        return Result(DONE, action.line(), target_app=self.app["path"], app=self.app["name"])


class HistoryPlanner(Planner):
    def __init__(self, replies: list[str], cloud: bool = True) -> None:
        super().__init__(replies, cloud)
        self.histories: list[list[str]] = []

    def plan(self, lang, transcript, snap, history, notes=None, system=None):
        self.histories.append(list(history))
        yield from super().plan(lang, transcript, snap, history, notes, system)


SENTENCES = [
    ("en", "make a folder called {} in Notes", "make a folder called {} in Notes and show the sidebar"),
    ("es", "creá una carpeta llamada {} en Notes", "creá una carpeta llamada {} en Notes y mostrá la barra lateral"),
]
SHOW = 'press button "Show sidebar"'


def carried_out(sentence: str, lang: str, replies: list[str], desk: Desk | None = None,
                defer: Callable[[Callable[[], None]], None] | None = None) -> tuple[Course, Desk, HistoryPlanner]:
    desk, planner = desk or SidebarDesk(), HistoryPlanner(replies)
    session = DeskSession(desk, planner)
    session.courses = []
    session.learn_later = defer or session.learn_later
    session.handle(sentence, lang)

    return session.courses[0], desk, planner


@pytest.mark.parametrize("lang, short, longer", SENTENCES)
def test_the_known_part_runs_alone_and_the_planner_is_told_and_does_the_rest(lang: str, short: str, longer: str) -> None:
    carried_out(short.format("Taxes"), lang, [*LEARNING, NAMING])

    course, desk, planner = carried_out(longer.format("Trips"), lang, [SHOW, "done", NAMING])

    assert course.report.finished and desk.rows == ["Trips"] and desk.has_sidebar
    assert planner.histories[0] == ['run "create folder" "Trips"']


@pytest.mark.parametrize("lang, short, longer", SENTENCES)
def test_the_known_part_does_not_finish_the_task(lang: str, short: str, longer: str) -> None:
    carried_out(short.format("Taxes"), lang, [*LEARNING, NAMING])

    course, desk, _ = carried_out(longer.format("Trips"), lang, [])

    assert desk.rows == ["Trips"] and not course.report.finished


@pytest.mark.parametrize("lang, short, longer", SENTENCES)
def test_a_task_that_began_with_a_known_part_is_learned_whole(lang: str, short: str, longer: str) -> None:
    carried_out(short.format("Taxes"), lang, [*LEARNING, NAMING])
    carried_out(longer.format("Trips"), lang, [SHOW, "done", 'note "1 show sidebar: shows the sidebar"'])

    course, desk, planner = carried_out(longer.format("Work"), lang, [])

    assert course.report.finished and desk.rows == ["Work"] and desk.has_sidebar
    assert planner.requests == []
    assert [line.line() for line in course.trace.ran] == ['run "create folder" "Work"', 'run "show sidebar"']


@pytest.mark.parametrize("lang, short, longer", SENTENCES)
def test_a_known_part_that_stops_midway_is_left_to_the_planner(lang: str, short: str, longer: str) -> None:
    carried_out(short.format("Taxes"), lang, [*LEARNING, NAMING])
    desk = SidebarDesk()
    desk.confirm = "Create"

    course, desk, planner = carried_out(longer.format("Trips"), lang, ["press #3", SHOW, "done", NAMING], desk)

    assert course.report.finished and desk.rows == ["Trips"] and desk.has_sidebar
    assert planner.histories[0][0].startswith('run "create folder" "Trips"   -> failed: step 3 of 3')


@pytest.mark.parametrize("cloud, sees_content", [(True, False), (False, True)])
def test_a_planner_that_is_not_told_what_ran_gets_the_whole_request(cloud: bool, sees_content: bool) -> None:
    carried_out("make a folder called Taxes in Notes", "en", [*LEARNING, NAMING])
    desk, planner = SidebarDesk(), Planner(["done"], cloud)
    planner.sees_content = sees_content

    DeskSession(desk, planner).handle("make a folder called Trips in Notes and show the sidebar", "en")

    assert desk.ran == [] and planner.requests


def test_a_correction_also_takes_back_the_request_of_the_part_that_ran() -> None:
    carried_out("make a folder called Taxes in Notes", "en", [*LEARNING, NAMING])
    course, _, _ = carried_out("make a folder called Trips in Notes and show the sidebar", "en", [SHOW, "done", NAMING])

    course.forget()

    assert store.load().requests == ()
