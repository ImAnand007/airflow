from urllib.parse import quote_plus

import pytest

from runtime.fast import READY, Router, Step

FAKE_APPS = {
    "maps": "/System/Applications/Maps.app",
    "mapas": "/System/Applications/Maps.app",
    "notes": "/System/Applications/Notes.app",
    "notas": "/System/Applications/Notes.app",
    "safari": "/Applications/Safari.app",
}
SEARCH_PREFIX = 'open_url "https://www.google.com/search?q='
YOUTUBE_SEARCH_PREFIX = 'open_url "https://www.youtube.com/results?search_query='
NOTE_LINES = ('open_app "Notes"', "key cmd+n", 'type "{text}"')


def router() -> Router:
    """Build a real router on fake apps and no browser lookup."""
    rules = Router(apps_index=lambda: FAKE_APPS, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None

    return rules


def executable_lines(steps: list[Step]) -> list[str]:
    """Action lines the rules would execute without asking a model."""
    lines: list[str] = []
    for step in steps:
        if step.status != READY:
            continue
        if step.line:
            lines.append(step.line)
        lines.extend(step.recipe)

    return lines


@pytest.mark.parametrize(("text", "code"), [
    ('translate "open Safari and open Notes"', "en"),
    ('say "open maps and close Notes"', "en"),
    ('traducí "abrí Safari y abrí Notas"', "es"),
    ('decí "abrí mapas y cerrá Notas"', "es"),
    ('translate "open Safari and open Notes', "en"),
])
def test_quoted_conjunctions_never_become_actions(text: str, code: str) -> None:
    """Commands quoted inside a request stay content in both languages."""
    steps = router().parse(text, code, final=True)

    assert executable_lines(steps) == [], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code", "query"), [
    ('buscá "gatos y abrí GitHub"', "es", "gatos y abrí GitHub"),
    ('search for "cats and open Notes"', "en", "cats and open Notes"),
])
def test_quoted_query_contents_keep_their_conjunctions(
        text: str, code: str, query: str) -> None:
    """A conjunction inside a quoted search query stays part of the query."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    expected = f'{SEARCH_PREFIX}{quote_plus(query)}"'
    assert lines == [expected], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code", "said"), [
    ("write a note that says call Ana, search for it on YouTube", "en", "call Ana, search for it on YouTube"),
    ("anotá comprar leche, buscalo en YouTube", "es", "comprar leche, buscalo en YouTube"),
])
def test_dictated_notes_with_a_search_suffix_are_typed_not_searched(
        text: str, code: str, said: str) -> None:
    """A note recipe wins over the trailing search suffix and keeps the words as content."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    expected = [line.format(text=said) for line in NOTE_LINES]
    assert lines == expected, text
    assert not any(line.startswith("open_url") for line in lines), text


@pytest.mark.parametrize(("text", "code"), [
    ("write a note that says call Ana and open Safari", "en"),
    ("anotá comprar leche y abrí Safari", "es"),
])
def test_partial_dictation_never_executes_a_command_inside_its_text(text: str, code: str) -> None:
    """A partial transcript inside dictated text executes nothing while it is still spoken."""
    steps = router().parse(text, code, final=False)

    assert executable_lines(steps) == [], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code", "said"), [
    ("write a note that says call Ana and open Safari", "en", "call Ana and open Safari"),
    ("anotá comprar leche y abrí Safari", "es", "comprar leche y abrí Safari"),
])
def test_dictated_conjunctions_are_typed_not_executed(
        text: str, code: str, said: str) -> None:
    """Words dictated into a note stay in the note even when they name a command."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    expected = [line.format(text=said) for line in NOTE_LINES]
    assert lines == expected, text


@pytest.mark.parametrize(("text", "code", "lines"), [
    ("open Safari and open Notes", "en", ['open_app "Safari"', 'open_app "Notes"']),
    ("abrí Safari y abrí Notas", "es", ['open_app "Safari"', 'open_app "Notes"']),
    ('open "Notes"', "en", ['open_app "Notes"']),
])
def test_unquoted_openings_and_actual_chains_still_execute(
        text: str, code: str, lines: list[str]) -> None:
    """Protecting quoted text leaves real openings and chains untouched."""
    steps = router().parse(text, code, final=True)

    assert executable_lines(steps) == lines, text


def test_a_quoted_suffix_never_turns_a_quoted_request_into_a_search() -> None:
    """Quoted text before a trailing suffix is never exfiltrated to a site search."""
    text = 'traducí "abrí Safari", buscalo en YouTube'
    steps = router().parse(text, "es", final=True)
    lines = executable_lines(steps)

    assert not any(line.startswith(YOUTUBE_SEARCH_PREFIX) for line in lines)
    assert not any(line.startswith("open_url") for line in lines)
