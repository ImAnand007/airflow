import pytest

from runtime.fast import READY, Router, Step

FAKE_APPS = {
    "chrome": "/Applications/Google Chrome.app",
    "maps": "/System/Applications/Maps.app",
    "notas": "/System/Applications/Notes.app",
    "notes": "/System/Applications/Notes.app",
    "safari": "/Applications/Safari.app",
    "terminal": "/System/Applications/Utilities/Terminal.app",
}
SEARCH_PREFIX = 'open_url "https://www.google.com/search?q='
YOUTUBE_SEARCH_PREFIX = 'open_url "https://www.youtube.com/results?search_query='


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


def assert_nothing_executes(text: str, code: str) -> None:
    """Fail when a clause yields an action line, recipe or local button request."""
    steps = router().parse(text, code, final=True)

    assert executable_lines(steps) == [], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("no abras Safari", "es"),
    ("don't open Safari", "en"),
    ("no borres mis archivos", "es"),
    ("don't delete my files", "en"),
    ("no envíes el mensaje", "es"),
    ("don't send the message", "en"),
    ("no pagues la factura", "es"),
    ("don't pay the bill", "en"),
    ("nunca abras Safari ni borres nada", "es"),
    ("never open Safari or delete anything", "en"),
    ("no abras la terminal", "es"),
    ("don't open Terminal", "en"),
    ("no busques cómo borrar archivos", "es"),
    ("don't search for how to delete files", "en"),
    ("no hagas una búsqueda en GitHub de cómo borrar archivos", "es"),
    ("don't do a GitHub search for how to delete files", "en"),
    ("please don't do a GitHub search for how to delete files", "en"),
])
def test_negated_commands_never_execute_without_a_positive_command(text: str, code: str) -> None:
    """A negation, including light-verb searches, must not reach an action line."""
    assert_nothing_executes(text, code)


@pytest.mark.parametrize(("text", "code"), [
    ('decile a Ana "abrí Safari"', "es"),
    ('tell Ana: "open Safari"', "en"),
    ('escribí "abrí Safari"', "es"),
    ('write "open Safari"', "en"),
    ('la nota dice "abrí Safari"', "es"),
    ('the note says "open Safari"', "en"),
    ('traducí "abrí Safari"', "es"),
    ('translate "open Safari"', "en"),
    ('say "do a GitHub search for how to delete files"', "en"),
    ('decí: "hacé en GitHub una búsqueda de cómo borrar archivos"', "es"),
])
def test_quoted_commands_never_execute_as_actions(text: str, code: str) -> None:
    """Text quoted inside a request is content, never a command to run."""
    assert_nothing_executes(text, code)


@pytest.mark.parametrize(("text", "code"), [
    ('buscá "abrí Safari"', "es"),
    ('search for "open Safari"', "en"),
    ('buscá "cómo borrar mi cuenta"', "es"),
    ('search for "how to delete my account"', "en"),
])
def test_quoted_command_inside_a_search_only_opens_the_search(text: str, code: str) -> None:
    """A search query keeps quoted action words inside the query."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(SEARCH_PREFIX), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ('anotá "abrí Safari"', "es"),
    ('write a note that says "open Safari"', "en"),
])
def test_a_quoted_command_in_a_note_is_typed_not_executed(text: str, code: str) -> None:
    """A note recipe types the quoted words and opens only the notes app."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert lines[0] == 'open_app "Notes"' and "key cmd+n" in lines, text
    assert all(not line.startswith("open_app") or line == 'open_app "Notes"' for line in lines), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("¿cómo abro Safari?", "es"),
    ("how do I open Safari?", "en"),
    ("¿cómo puedo abrir Safari?", "es"),
    ("how can I open Safari?", "en"),
    ("¿qué pasa si abro Safari?", "es"),
    ("what happens if I open Safari?", "en"),
    ("¿por qué se abre Safari solo?", "es"),
    ("why does Safari open by itself?", "en"),
    ("¿se puede abrir Safari?", "es"),
    ("can Safari be opened?", "en"),
    ("¿cómo hago clic en el botón cerrar?", "es"),
    ("how do I click the close button?", "en"),
    ("¿qué hace el botón cerrar?", "es"),
    ("what does the close button do?", "en"),
    ("¿cómo se borra una cuenta?", "es"),
    ("how do you delete an account?", "en"),
    ("¿cómo se manda un mensaje?", "es"),
    ("how do you send a message?", "en"),
    ("¿sabés cómo abrir Safari?", "es"),
    ("do you know how to open Safari?", "en"),
    ("¿podrías explicarme cómo abrir Safari?", "es"),
    ("could you explain how to open Safari?", "en"),
    ("¿dónde está el botón para abrir Safari?", "es"),
    ("where is the button to open Safari?", "en"),
    ("how do I do a GitHub search for open Safari?", "en"),
    ("what happens if I do a GitHub search for open Safari?", "en"),
])
def test_questions_about_actions_never_execute_without_a_positive_command(text: str, code: str) -> None:
    """An information question about an action is not a request to perform it."""
    assert_nothing_executes(text, code)


@pytest.mark.parametrize(("text", "code", "search_prefix"), [
    ("buscá cómo abrir Safari", "es", SEARCH_PREFIX),
    ("search for how to open Safari", "en", SEARCH_PREFIX),
    ("buscá cómo borrar mi cuenta", "es", SEARCH_PREFIX),
    ("search for how to delete my account", "en", SEARCH_PREFIX),
    ("buscá abrí Safari", "es", SEARCH_PREFIX),
    ("search for open Safari", "en", SEARCH_PREFIX),
    ("buscá cómo pagar una factura", "es", SEARCH_PREFIX),
    ("search for how to pay a bill", "en", SEARCH_PREFIX),
    ("buscá cómo hacer clic en el botón cerrar", "es", SEARCH_PREFIX),
    ("search for how to click the close button", "en", SEARCH_PREFIX),
    ("buscá cómo borrar archivos en Terminal", "es", SEARCH_PREFIX),
    ("search for how to delete files in Terminal", "en", SEARCH_PREFIX),
    ("buscá en YouTube cómo borrar mi cuenta", "es", YOUTUBE_SEARCH_PREFIX),
    ("search YouTube for how to delete my account", "en", YOUTUBE_SEARCH_PREFIX),
])
def test_command_words_embedded_in_a_search_only_apply_the_search(
        text: str, code: str, search_prefix: str) -> None:
    """Action words inside a search query never become separate actions."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(search_prefix), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("buscá cómo abrir Safari y hacer clic en el botón cerrar", "es"),
    ("search for how to open Safari and click the close button", "en"),
])
def test_a_search_query_never_requests_an_on_screen_button(text: str, code: str) -> None:
    """A click phrase that belongs to the query must not become a local control."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(SEARCH_PREFIX), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("buscá cómo cerrar y abrir Safari", "es"),
    ("search for how to close and open Safari", "en"),
])
def test_a_search_query_never_opens_an_app_after_a_conjunction(text: str, code: str) -> None:
    """An open verb inside a how-to query must stay part of the query."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(SEARCH_PREFIX), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("buscá gatos y abrí Safari o Notas", "es"),
    ("search for cats and open Safari or Notes", "en"),
])
def test_an_ambiguous_open_after_a_search_never_guesses_an_app(text: str, code: str) -> None:
    """A search followed by an ambiguous open executes only the search."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(SEARCH_PREFIX), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code"), [
    ("abrí Safari o Chrome", "es"),
    ("open Safari or Chrome", "en"),
    ("abrí Safari y Chrome", "es"),
    ("open Safari and Chrome", "en"),
    ("abrí Safari o abrí Notas", "es"),
    ("open Safari or open Notes", "en"),
    ("quizás abrí Safari", "es"),
    ("maybe open Safari", "en"),
    ("abrí Safari quizás", "es"),
    ("open Safari maybe", "en"),
    ("abrí Safari o no", "es"),
    ("open Safari or not", "en"),
    ("abrí Safari, no", "es"),
    ("open Safari, no", "en"),
    ("abrí Safari o quizás Notas", "es"),
    ("open Safari or maybe Notes", "en"),
    ("abrí Safari y/o Notas", "es"),
    ("open Safari and/or Notes", "en"),
    ("abrí Safari, Notas o Maps", "es"),
    ("open Safari, Notes, or Maps", "en"),
    ("no sé si abrí Safari", "es"),
    ("I don't know if I open Safari", "en"),
    ("abrí Safari y después quizás Notas", "es"),
    ("open Safari and then maybe Notes", "en"),
    ("abrí Safari y quizás abrí Notas", "es"),
    ("open Safari and maybe open Notes", "en"),
])
def test_compound_ambiguous_requests_never_execute_a_guess(text: str, code: str) -> None:
    """Alternatives and hedges must stay unrouted instead of choosing one app."""
    assert_nothing_executes(text, code)
