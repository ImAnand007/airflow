from __future__ import annotations

import pytest

from runtime.longtask import AutomaticTurns
from runtime.progress.described import visible_goal
from runtime.progress.goals import parse_goal
from tests.support.progress_fakes import Replay


@pytest.mark.parametrize(("language", "request_text"), [
    ("es", "esperá hasta que haya una respuesta"),
    ("en", "play until there is a winner"),
])
def test_a_task_ends_well_when_what_it_waited_for_came_in_other_words(language: str, request_text: str) -> None:
    session = Replay([["Board"], ["Ana: 5"]], ["key left", "done"])

    report = session.handle(request_text, language, max_rounds=AutomaticTurns(12))

    assert report.finished and not report.error


@pytest.mark.parametrize(("language", "request_text"), [
    ("en", "keep turning pages until you see the March invoice"),
    ("en", "play until there's nothing left"),
    ("en", "wait until it says that it finished"),
    ("en", "wait until there is a message saying that it is over"),
    ("en", 'wait until there is no "Loading"'),
    ("en", "search until you find the report in the list"),
    ("es", "pasá de página hasta que aparezca la factura de marzo"),
    ("es", "jugá hasta que haya ganador"),
    ("es", "esperá hasta que diga que terminó"),
    ("es", "esperá hasta que haya más comentarios"),
    ("es", "bajá hasta encontrar el informe en la lista"),
])
def test_a_description_is_not_a_text_to_look_for(language: str, request_text: str) -> None:
    assert parse_goal(request_text, language) is not None
    assert visible_goal(request_text, language) is None


@pytest.mark.parametrize(("language", "request_text", "text"), [
    ("en", "scroll until you see orion", "orion"),
    ("en", "look until you see The Beatles", "the beatles"),
    ("en", "wait until it says ready", "ready"),
    ("en", "wait until there is 50%", "50%"),
    ("en", 'wait until there is "a winner"', "a winner"),
    ("en", "wait until you see the word Victory", "victory"),
    ("en", 'wait until you see the message "Ready"!', "ready"),
    ("en", "wait until there is a sign that says ready", "ready"),
    ("en", "search until you find Needle in the list", "needle"),
    ("en", "play until there is a 128", "128"),
    ("es", "esperá hasta que haya “un ganador”.", "un ganador"),
    ("es", "esperá hasta que aparezca La Renga", "la renga"),
    ("es", "esperá hasta que aparezca un cartel que diga listo", "listo"),
    ("es", "bajá hasta encontrar Informe.pdf en la lista", "informe.pdf"),
])
def test_a_text_that_is_named_is_still_looked_for(language: str, request_text: str, text: str) -> None:
    goal = visible_goal(request_text, language)

    assert goal is not None and goal.target == text
