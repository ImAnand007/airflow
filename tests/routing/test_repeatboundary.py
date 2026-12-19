from __future__ import annotations

from collections.abc import Callable

from runtime.fast import READY, WAIT, Router


class FakeMemory:
    def __init__(self, lines: dict[tuple[str, str], str]) -> None:
        self.lines = dict(lines)

    def resolve(self, name: str, lang: str) -> str | None:
        return self.lines.get((name, lang))


def _router(memory: object | None = None, apps_index: Callable[[], dict[str, str]] | None = None) -> Router:
    return Router(
        memory=memory,
        apps_index=apps_index or (lambda: {}),
        apps_resolve=lambda name, cutoff=0.72, prefix=True: None,
    )


def test_a_repeat_does_not_close_a_scroll_prefix_before_the_clause_ends() -> None:
    router = _router()

    partial = router.parse("subí hasta que te diga", "es")
    final = router.parse("subí hasta que te diga", "es", final=True)

    assert [(step.status, step.repeat) for step in partial] == [(WAIT, False)]
    assert [(step.line, step.repeat) for step in final] == [("scroll up", True)]


def test_a_bare_repeat_scroll_waits_until_the_clause_is_closed() -> None:
    router = _router()

    partial = router.parse("scrolleá sin parar", "es")
    final = router.parse("scrolleá sin parar", "es", final=True)

    assert [(step.status, step.line, step.repeat) for step in partial] == [(WAIT, None, False)]
    assert [(step.line, step.repeat) for step in final] == [("scroll down", True)]


def test_a_repeat_volume_recipe_waits_until_the_clause_is_closed() -> None:
    router = _router()

    partial = router.parse("subí el volumen hasta que te diga", "es")
    final = router.parse("subí el volumen hasta que te diga", "es", final=True)

    assert all(not step.repeat for step in partial)
    assert [(step.line, step.repeat) for step in final] == [("key volumeup", True)]


def test_a_taught_name_waits_while_an_installed_app_could_still_get_longer() -> None:
    memory = FakeMemory({("notas", "es"): 'open_url "https://notes.example"'})
    installed = {"notas": "/Applications/Notes.app", "notas de voz": "/Applications/VoiceMemos.app"}
    router = _router(memory=memory, apps_index=lambda: installed)

    partial = router.parse("abrime las notas", "es")
    longer = router.parse("abrime las notas de voz", "es")
    final = router.parse("abrime las notas", "es", final=True)

    assert [(step.status, step.line) for step in partial] == [(WAIT, None)]
    assert [(step.status, step.line) for step in longer] == [(READY, 'open_app "VoiceMemos"')]
    assert [(step.status, step.line, step.remembered) for step in final] == [
        (READY, 'open_url "https://notes.example"', "notas")]


def test_a_taught_name_waits_while_a_known_site_could_still_get_longer() -> None:
    memory = FakeMemory({("google", "en"): 'open_url "https://calendar.google.com"'})
    router = _router(memory=memory)

    partial = router.parse("open google", "en")
    final = router.parse("open google", "en", final=True)

    assert [(step.status, step.line) for step in partial] == [(WAIT, None)]
    assert [(step.status, step.line, step.remembered) for step in final] == [
        (READY, 'open_url "https://calendar.google.com"', "google")]


def test_a_taught_name_with_no_longer_match_stays_ready_before_the_clause_closes() -> None:
    memory = FakeMemory({("maps", "en"): 'open_url "https://maps.example"'})
    router = _router(memory=memory, apps_index=lambda: {"maps": "/Applications/Maps.app"})

    steps = router.parse("open maps", "en")

    assert [(step.status, step.line, step.remembered) for step in steps] == [
        (READY, 'open_url "https://maps.example"', "maps")]
