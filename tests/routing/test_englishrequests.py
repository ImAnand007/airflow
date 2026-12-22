import pytest

from runtime.fast import READY, Router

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
