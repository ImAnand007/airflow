import pytest

from runtime.fast import READY, Router, Step

FAKE_APPS = {
    "notes": "/System/Applications/Notes.app",
    "notas": "/System/Applications/Notes.app",
    "safari": "/Applications/Safari.app",
}
SEARCH_PREFIX = 'open_url "https://www.google.com/search?q='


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
    ("buscá cómo abrir y buscar marcadores", "es"),
    ("search for how to open and search bookmarks", "en"),
    ("busca como abrir y cerrar Safari", "es"),
    ("search for how can I open and close Safari", "en"),
])
def test_a_how_to_search_keeps_instruction_conjunctions_in_the_query(text: str, code: str) -> None:
    """A how-to search never turns a later instruction verb into a command."""
    steps = router().parse(text, code, final=True)
    lines = executable_lines(steps)

    assert len(lines) == 1 and lines[0].startswith(SEARCH_PREFIX), text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("text", "code", "lines"), [
    ("buscá hoteles y abrí GitHub", "es",
     ['open_url "https://www.google.com/search?q=hoteles"', 'open_url "https://github.com"']),
    ("search for cats and open Notes", "en",
     ['open_url "https://www.google.com/search?q=cats"', 'open_app "Notes"']),
])
def test_a_plain_search_still_splits_a_real_chained_action(
        text: str, code: str, lines: list[str]) -> None:
    """Conjunction protection only applies inside a how-to instruction query."""
    steps = router().parse(text, code, final=True)

    assert executable_lines(steps) == lines, text
