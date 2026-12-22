import pytest

from benchmark.challenges.desktop import router
from runtime.fast import READY, Step

_QUOTED_LITERALS = (
    ("en", "translate ‘don’t open Safari and open Notes’"),
    ("en", "say ‘O’Brien is here and open Notes’ now"),
    ("en", "write ‘it’s late and open Notes’"),
    ("es", "traducí ‘O’Brien está acá y abrí Notas’"),
    ("es", "escribí ‘O’Brien está acá y abrí Notas’"),
)
_CLOSED_LITERALS = (
    ("en", "translate ‘don’t open Safari and open Notes’, open Safari"),
    ("en", "say ‘O’Brien is here and open Notes’ and open Safari"),
    ("es", "traducí ‘O’Brien está acá y abrí Notas’, abrí Safari"),
    ("es", "escribí ‘O’Brien está acá y abrí Notas’ y abrí Safari"),
)


def _without_closing_curly_quote(text: str) -> str:
    closing = text.rindex("’")

    return text[:closing] + text[closing + 1:]


_PARTIAL_CUTS = tuple(
    (code, _without_closing_curly_quote(text)) for code, text in _QUOTED_LITERALS)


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


@pytest.mark.parametrize(("code", "text"), _QUOTED_LITERALS)
@pytest.mark.parametrize("final", [True, False])
def test_curly_quoted_commands_never_execute_inside_the_literal(
        code: str, text: str, final: bool) -> None:
    """Commands inside a curly quotation stay literal in final and partial transcripts; one dictated is written."""
    steps = router(code).parse(text, code, final=final)

    assert [line for line in executable_lines(steps) if not (final and line.startswith("type "))] == [], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("code", "text"), _PARTIAL_CUTS)
def test_partial_cuts_of_curly_quoted_literals_never_execute_commands(
        code: str, text: str) -> None:
    """A literal cut before its closing quote still protects commands inside it."""
    steps = router(code).parse(text, code, final=False)

    assert executable_lines(steps) == [], text
    assert not any(step.control for step in steps), text


@pytest.mark.parametrize(("code", "text"), _CLOSED_LITERALS)
@pytest.mark.parametrize("final", [True, False])
def test_commands_after_an_intentional_curly_close_still_execute(
        code: str, text: str, final: bool) -> None:
    """A command after the true closing quote still runs."""
    steps = router(code).parse(text, code, final=final)

    assert executable_lines(steps) == ['open_app "Safari"'], text
    assert not any(step.control for step in steps), text
