from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.snapshot import Element, Snapshot
from tests.support.live_fakes import FakeExecutor, FakeSession, FinishedCloud

PLACE = "buscá el Obelisco de Buenos Aires"
PLACE_RESULTS = 'open_url "https://www.google.com/search?q=Obelisco+de+Buenos+Aires"'
NAMED_WEB = "buscá en la web el Obelisco de Buenos Aires"
THEN_A_SITE = "buscá el Obelisco de Buenos Aires, abrí wikipedia"
SCROLL_FIRST = "bajá un poco, buscá el Obelisco de Buenos Aires y abrí el primero"
SEARCH_FIELD = Element(id=1, role="AXTextField", subrole="AXSearchField", kind="searchfield", label="Buscar")
BUTTON = Element(id=2, role="AXButton", kind="button", label="Guías")
MAPS = {"bundle_id": "com.example.maps", "name": "Maps"}
BROWSER = {"bundle_id": "com.google.Chrome", "name": "Google Chrome"}


class FrontCommand(LiveCommand):
    """A command whose window, when it is read late, is the one the test gives."""

    late: Snapshot | None = None
    late_reads = 0

    def _screen(self) -> Snapshot:
        self.late_reads += 1
        assert self.late is not None

        return self.late


Start = Callable[..., FrontCommand]


@pytest.fixture
def start() -> Iterator[Start]:
    started: list[FrontCommand] = []

    def begin(front: Snapshot | None, has_planner: bool = True) -> FrontCommand:
        router = Router(apps_index=lambda: {}, apps_resolve=lambda *_, **__: None, is_folder=lambda _: True)
        router.browser_path = lambda: None
        command = FrontCommand(FakeSession(), FakeExecutor(), router=router, log=lambda *_: None,
                               cloud=FinishedCloud() if has_planner else None, decide=lambda note: None)
        command.pre_snap = front
        started.append(command)

        return command

    yield begin

    for command in started:
        command.close()


def _window(app: dict, *elements: Element) -> Snapshot:
    return Snapshot(app=app, window="Fixture", elements=list(elements))


def _hear_twice(command: LiveCommand, text: str) -> None:
    command.update(text, "es")
    command.update(text, "es")
    command.q.join()


def test_a_plain_search_over_an_app_that_can_search_goes_to_the_planner(start: Start) -> None:
    command = start(_window(MAPS, SEARCH_FIELD, BUTTON))

    command.finish(PLACE, "es")

    assert command.ex.ran == []
    assert command.session.calls == []
    assert command.cloud.calls == [(PLACE, [])]


@pytest.mark.parametrize(("front", "request_text"), [
    (_window(MAPS, SEARCH_FIELD), NAMED_WEB),
    (_window(MAPS, BUTTON), PLACE),
    (_window(BROWSER, SEARCH_FIELD), PLACE),
])
def test_other_searches_still_open_their_results_at_once(start: Start, front: Snapshot, request_text: str) -> None:
    command = start(front)

    command.finish(request_text, "es")

    assert command.ex.ran == [PLACE_RESULTS]
    assert command.cloud.calls == []


def test_a_search_with_no_planner_still_opens_the_web(start: Start) -> None:
    command = start(_window(MAPS, SEARCH_FIELD), has_planner=False)

    command.finish(PLACE, "es")

    assert command.ex.ran == [PLACE_RESULTS]


def test_a_search_heard_while_the_person_speaks_does_not_open_the_web_over_the_app(start: Start) -> None:
    command = start(_window(MAPS, SEARCH_FIELD))

    _hear_twice(command, THEN_A_SITE)

    assert command.ex.ran == []


def test_a_search_heard_while_the_person_speaks_opens_at_once_where_nothing_else_searches(start: Start) -> None:
    command = start(_window(MAPS, BUTTON))

    _hear_twice(command, THEN_A_SITE)

    assert PLACE_RESULTS in command.ex.ran


def test_a_window_that_was_not_read_in_time_is_read_before_the_web_opens(start: Start) -> None:
    command = start(None)
    command.late = _window(MAPS, SEARCH_FIELD)

    _hear_twice(command, THEN_A_SITE)
    command.finish(PLACE, "es")

    assert command.ex.ran == []
    assert command.cloud.calls == [(PLACE, [])]


def test_a_request_that_is_not_a_plain_search_reads_no_window(start: Start) -> None:
    command = start(None)

    command.finish(NAMED_WEB, "es")

    assert command.late_reads == 0


def test_a_search_after_a_step_that_already_ran_is_left_to_the_planner(start: Start) -> None:
    command = start(_window(MAPS, SEARCH_FIELD))
    command.fired[0], command.fired_text[0] = "scroll down", "bajá un poco"

    command.finish(SCROLL_FIRST, "es")

    assert PLACE_RESULTS not in command.ex.ran
    assert [text for text, _ in command.cloud.calls] == [SCROLL_FIRST]


ADDRESS_BOX = Element(id=1, role="AXTextField", kind="textfield", label="", value="A1", handle="box", in_web=True)
NOTE_LINES = ('open_app "/Applications/Notes.app"', "key cmd+n")


@pytest.mark.parametrize(("said", "code", "front", "is_planned"), [
    ("anotá los gastos: lunes 1200, martes 800", "es", _window(BROWSER, ADDRESS_BOX), True),
    ("che, anotame los gastos: lunes 1200", "es", _window(BROWSER, ADDRESS_BOX), True),
    ("jot down the expenses: monday 1200", "en", _window(BROWSER, ADDRESS_BOX), True),
    ("creá una nota que diga lunes 1200", "es", _window(BROWSER, ADDRESS_BOX), False),
    ("anotá comprar leche", "es", _window(BROWSER, BUTTON), False),
])
def test_what_is_noted_down_over_a_sheet_goes_to_the_planner(
        start: Start, said: str, code: str, front: Snapshot, is_planned: bool) -> None:
    command = start(front)
    command.router._apps_index = lambda: {"notas": "/Applications/Notes.app", "notes": "/Applications/Notes.app"}

    command.finish(said, code)

    assert bool(command.cloud.calls) is is_planned
    assert any(line.startswith("open_app") for line in command.ex.ran) is not is_planned
