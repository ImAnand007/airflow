import pytest

from runtime.fast import BRAIN, READY, WAIT, Router
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeSession

APPS = {
    "calendar": "/Fixture/Calendar.app",
    "fotos": "/Fixture/Photos.app",
    "photos": "/Fixture/Photos.app",
    "safari": "/Fixture/Safari.app",
}
PAUSE_IN_MILLISECONDS = 200


def _router() -> Router:
    router = Router(apps_index=lambda: APPS, apps_resolve=lambda *names, **options: None, is_folder=lambda path: True)
    router.browser_path = lambda: None
    for language in ("en", "es"):
        router.pack(language).folders.update({"pictures": "~/Pictures", "imagenes": "~/Pictures"})

    return router


def _opened_while_speaking(request: str, language: str) -> list[str]:
    executor = FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=_router(), log=lambda *_: None, decide=lambda _: None)
    words = request.split()

    try:
        for count in range(1, len(words) + 1):
            for _ in range(2):
                live.update(" ".join(words[:count]), language)
        live._drain()
    finally:
        live.close()

    return executor.ran


def _heard(request: str, language: str, quiet_in_milliseconds: float = 0.0) -> list[tuple[str, str | None]]:
    steps = _router().parse(request, language, quiet_ms=quiet_in_milliseconds)

    return [(step.status, step.line) for step in steps]


@pytest.mark.parametrize(("request_text", "language"), [
    ("show me pictures of cats", "en"),
    ("show me photos of my trip", "en"),
    ("can you show me photos of dogs", "en"),
    ("i want to see pictures of dogs", "en"),
    ("mostrame fotos de gatos", "es"),
    ("mostrame imágenes de gatos", "es"),
    ("quiero ver fotos de perros", "es"),
])
def test_what_to_show_opens_nothing_before_the_request_is_whole(request_text: str, language: str) -> None:
    assert _opened_while_speaking(request_text, language) == []


@pytest.mark.parametrize(("request_text", "language", "line"), [
    ("show me my calendar", "en", 'open_app "Calendar"'),
    ("show me pictures", "en", 'open_path "~/Pictures"'),
    ("mostrame mis fotos", "es", 'open_app "Photos"'),
])
def test_what_to_show_opens_once_the_user_pauses(request_text: str, language: str, line: str) -> None:
    assert _heard(request_text, language) == [(WAIT, None)]
    assert _heard(request_text, language, PAUSE_IN_MILLISECONDS) == [(READY, line)]


def test_what_to_show_opens_when_another_order_follows() -> None:
    assert _heard("show me Safari and open Photos", "en")[0] == (READY, 'open_app "Safari"')


@pytest.mark.parametrize(("request_text", "language"), [
    ("show me pictures of", "en"),
    ("open pictures of", "en"),
    ("abrí imágenes de", "es"),
])
def test_a_pause_after_a_joining_word_does_not_open_the_folder(request_text: str, language: str) -> None:
    assert _heard(request_text, language, PAUSE_IN_MILLISECONDS) == [(WAIT, None)]
    assert _router().parse(request_text, language, final=True)[0].status == BRAIN


@pytest.mark.parametrize(("request_text", "language", "line"), [
    ("open Photos", "en", 'open_app "Photos"'),
    ("go to my calendar", "en", 'open_app "Calendar"'),
    ("abrí Fotos", "es", 'open_app "Photos"'),
])
def test_an_open_request_still_opens_while_the_user_is_speaking(request_text: str, language: str, line: str) -> None:
    assert _heard(request_text, language) == [(READY, line)]
    assert _opened_while_speaking(request_text, language) == [line]
