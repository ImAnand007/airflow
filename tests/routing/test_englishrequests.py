import pytest

from runtime.fast import BRAIN, READY, WAIT, Router
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeSession

APPS = {
    "calendar": "/Fixture/Calendar.app",
    "google chrome": "/Fixture/Google Chrome.app",
    "notes": "/Fixture/Notes.app",
    "safari": "/Fixture/Safari.app",
    "slack": "/Fixture/Slack.app",
}


def _router() -> Router:
    router = Router(apps_index=lambda: APPS, apps_resolve=lambda *names, **options: None, is_folder=lambda path: True)
    router.browser_path = lambda: None

    return router


def _opened_while_speaking(request: str) -> list[str]:
    executor = FakeExecutor()
    live = LiveCommand(FakeSession(), executor, router=_router(), log=lambda *_: None, decide=lambda _: None)
    words = request.split()

    try:
        for count in range(1, len(words) + 1):
            live.update(" ".join(words[:count]), "en")
        live._drain()
    finally:
        live.close()

    return executor.ran


def _lines(request: str, is_final: bool = True) -> list[tuple[str, tuple[str, ...] | str | None]]:
    steps = _router().parse(request, "en", final=is_final)

    return [(step.status, step.recipe or step.line) for step in steps]


@pytest.mark.parametrize("request_text", [
    "take a note that says buy milk",
    "take a note saying buy milk",
    "take a note to buy milk",
    "make a note to buy milk",
    "make me a note that says buy milk",
    "could you write a note that says buy milk",
])
def test_a_dictated_note_keeps_only_what_it_has_to_say(request_text: str) -> None:
    assert _lines(request_text) == [(READY, ('open_app "Notes"', "key cmd+n", 'type "buy milk"'))]


@pytest.mark.parametrize(("request_text", "line"), [
    ("can you go to YouTube", 'open_url "https://www.youtube.com"'),
    ("could you bring up Slack please", 'open_app "Slack"'),
    ("can you pull up my calendar", 'open_app "Calendar"'),
    ("visit apple.com", 'open_url "https://apple.com"'),
    ("open Safari, thanks", 'open_app "Safari"'),
    ("open Safari. Thank you.", 'open_app "Safari"'),
    ("open Slack again", 'open_app "Slack"'),
    ("open Chrome", 'open_app "Google Chrome"'),
])
def test_everyday_ways_to_ask_for_a_place_open_it_with_no_model(request_text: str, line: str) -> None:
    assert _lines(request_text) == [(READY, line)]


@pytest.mark.parametrize(("request_text", "lines"), [
    ("can you turn up the volume", ("key volumeup", "key volumeup")),
    ("turn it up a bit", ("key volumeup", "key volumeup")),
    ("could you turn the volume down please", ("key volumedown", "key volumedown")),
    ("decrease the volume", ("key volumedown", "key volumedown")),
    ("can you mute my Mac", ("key mute",)),
    ("can you pause the music", ("key playpause",)),
    ("turn off the music", ("key playpause",)),
    ("could you skip this song", ("key next",)),
    ("go to the next song", ("key next",)),
    ("go to the previous song", ("key previous",)),
])
def test_polite_playback_and_volume_requests_press_their_key_with_no_model(
        request_text: str, lines: tuple[str, ...]) -> None:
    assert _lines(request_text) == [(READY, lines)]


@pytest.mark.parametrize("request_text", [
    "find my email from Ana",
    "find my mail from Ana",
    "search for my electricity bill",
    "can you find my tax return",
    "find my latest invoice please",
    "look for my passport scan",
    "search my email for the invoice",
    "search my Mac for the budget spreadsheet",
    "find the file called budget",
    "search for files named invoice",
    "find my notes in Gmail",
    "look for my notes in Google Drive",
])
def test_what_only_the_user_has_is_never_looked_up_on_the_web(request_text: str) -> None:
    assert _lines(request_text) == [(BRAIN, None)]


@pytest.mark.parametrize("opening", ["Chrome", "Gmail"])
def test_what_only_the_user_has_is_not_looked_up_on_the_web_after_opening_a_place(opening: str) -> None:
    opened, searched = _lines(f"open {opening} and find my email from Ana")

    assert opened[0] == READY
    assert searched == (BRAIN, None)


def test_what_only_the_user_has_is_not_looked_up_from_a_page_of_web_results() -> None:
    steps = _router().parse("find my tax return", "en", final=True, site="https://www.google.com/search?q=shoes")

    assert [(step.status, step.line) for step in steps] == [(BRAIN, None)]


@pytest.mark.parametrize(("request_text", "address"), [
    ("find my favorite song on YouTube", "https://www.youtube.com/results?search_query=my+favorite+song"),
    ("search for files on GitHub", "https://github.com/search?q=files"),
    ("search for files named invoice on GitHub", "https://github.com/search?q=files+named+invoice"),
    ("find my nearest pharmacy", "https://www.google.com/search?q=nearest+pharmacy"),
    ("find my passport office", "https://www.google.com/search?q=passport+office"),
    ("look up my favorite band's photos", "https://www.google.com/search?q=favorite+band%27s+photos"),
    ("find a file manager for Mac", "https://www.google.com/search?q=file+manager+for+Mac"),
    ("find me the cheapest flight to London", "https://www.google.com/search?q=cheapest+flight+to+London"),
])
def test_a_public_subject_is_still_searched_directly(request_text: str, address: str) -> None:
    assert _lines(request_text) == [(READY, f'open_url "{address}"')]


@pytest.mark.parametrize("request_text", [
    "google my resume",
    "find my resume on Google",
    "in Google search my resume",
    "search the web for my resume",
    "find my resume online",
])
def test_a_web_search_the_user_asks_for_by_name_still_runs(request_text: str) -> None:
    assert _lines(request_text) == [(READY, 'open_url "https://www.google.com/search?q=resume"')]


def test_a_site_opened_by_the_same_request_is_still_searched() -> None:
    assert _lines("open Google and find my resume")[1] == (
        READY, 'open_url "https://www.google.com/search?q=resume"')
    assert _lines("open YouTube and find my notes")[1] == (
        READY, 'open_url "https://www.youtube.com/results?search_query=my+notes"')


@pytest.mark.parametrize(("request_text", "address"), [
    ("search for shoes on Amazon and open Notes", "https://www.amazon.com/s?k=shoes"),
    ("find a flight to London and then open Notes", "https://www.google.com/search?q=flight+to+London"),
])
def test_a_search_opens_while_the_user_is_still_speaking(request_text: str, address: str) -> None:
    assert _opened_while_speaking(request_text)[:1] == [f'open_url "{address}"']


def test_nothing_only_the_user_has_is_looked_up_while_the_user_is_still_speaking() -> None:
    opened = _opened_while_speaking("find my email from Ana and open Notes")

    assert _lines("find my email from Ana", is_final=False) == [(WAIT, None)]
    assert not any(line.startswith("open_url") for line in opened)


def test_a_question_looked_up_on_a_named_site_keeps_its_words() -> None:
    assert _lines("find how to tie a tie, look it up on YouTube") == [
        (READY, 'open_url "https://www.youtube.com/results?search_query=find+how+to+tie+a+tie"')]


@pytest.mark.parametrize("request_text", [
    "find the cheapest one on this page",
    "search the page for shoes and open Notes",
])
def test_a_short_search_is_never_typed_as_dictation(request_text: str) -> None:
    typed = [line for _, lines in _lines(request_text) for line in ([lines] if isinstance(lines, str) else lines or ())
             if line.startswith("type ")]

    assert typed == []
