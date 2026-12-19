import pytest

from runtime.fast import READY, Router

_INSTALLED_APPS = {
    "safari": "/Applications/Safari.app",
    "maps": "/Applications/Maps.app",
    "notas": "/System/Applications/Notes.app",
}


def _no_resolve(name: str, cutoff: float = 0.72, prefix: bool = True) -> None:
    return None


def _plain_router() -> Router:
    return Router(
        apps_index=lambda: dict(_INSTALLED_APPS),
        apps_resolve=_no_resolve,
        is_folder=lambda path: False,
    )


class _CountingRouter(Router):
    def __init__(self) -> None:
        super().__init__(
            apps_index=lambda: dict(_INSTALLED_APPS),
            apps_resolve=_no_resolve,
            is_folder=lambda path: False,
        )
        self.calls: list[tuple[str, str]] = []

    def clauses(self, text: str, code: str) -> list[tuple[str, int, list[str], list[str], str]]:
        self.calls.append((text, code))
        return super().clauses(text, code)


class _InjectedClausesRouter(Router):
    def __init__(self, clauses: list[tuple[str, int, list[str], list[str], str]]) -> None:
        super().__init__(
            apps_index=lambda: dict(_INSTALLED_APPS),
            apps_resolve=_no_resolve,
            is_folder=lambda path: False,
        )
        self.fixed_clauses = clauses
        self.calls: list[tuple[str, str]] = []

    def clauses(self, text: str, code: str) -> list[tuple[str, int, list[str], list[str], str]]:
        self.calls.append((text, code))
        return self.fixed_clauses


@pytest.mark.parametrize(
    ("text", "code", "expected_line"),
    [("abrí Safari", "es", 'open_app "Safari"'), ("open Maps", "en", 'open_app "Maps"')],
)
def test_common_command_parses_clauses_once_for_its_language(
    text: str, code: str, expected_line: str
) -> None:
    router = _CountingRouter()

    steps = router.parse(text, code, final=True)

    assert router.calls == [(text, code)]
    assert [(step.status, step.line) for step in steps] == [(READY, expected_line)]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("abrí Safari y buscá Spinetta", "es"),
        ("open Maps and search for Spinetta", "en"),
    ],
)
def test_counting_router_returns_same_steps_as_plain_router(text: str, code: str) -> None:
    counting = _CountingRouter()
    plain = _plain_router()

    assert counting.parse(text, code, final=True) == plain.parse(text, code, final=True)
    assert counting.calls == [(text, code)]


@pytest.mark.parametrize(
    ("text", "detected_code", "corrected_code"),
    [("abrí Safari", "en", "es"), ("open Maps", "es", "en")],
)
def test_misdetected_language_reuses_clauses_once_per_tried_language(
    text: str, detected_code: str, corrected_code: str
) -> None:
    router = _CountingRouter()

    steps = router.parse(text, detected_code, final=True)

    assert steps == _plain_router().parse(text, corrected_code, final=True)
    assert router.calls == [(text, detected_code), (text, corrected_code)]


def test_injected_clauses_are_reused_once_without_mutating_tokens() -> None:
    tokens = ["abrí", "safari"]
    raw = ["abrí", "Safari"]
    router = _InjectedClausesRouter([("open", 1, tokens, raw, "Safari")])

    steps = router.parse("abrí Safari", "es", final=True)

    assert router.calls == [("abrí Safari", "es")]
    assert [(step.status, step.line) for step in steps] == [(READY, 'open_app "Safari"')]
    assert tokens == ["abrí", "safari"]
    assert raw == ["abrí", "Safari"]


def test_mutated_injected_clauses_take_effect_on_next_parse_without_caching() -> None:
    tokens = ["abrí", "safari"]
    raw = ["abrí", "Safari"]
    clauses = [("open", 1, tokens, raw, "Safari")]
    router = _InjectedClausesRouter(clauses)

    first = router.parse("abrí Safari", "es", final=True)
    tokens[:] = ["abrí", "notas"]
    raw[:] = ["abrí", "Notas"]
    clauses[0] = ("open", 1, tokens, raw, "Notas")
    second = router.parse("abrí Safari", "es", final=True)

    assert first[0].line == 'open_app "Safari"'
    assert second[0].line == 'open_app "Notes"'
    assert router.calls == [("abrí Safari", "es"), ("abrí Safari", "es")]
