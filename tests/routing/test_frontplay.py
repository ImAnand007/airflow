from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.session import Report
from tests.routing.test_routing import VIDEO, Commands, button


class Planner:
    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple[str, ...]]] = []

    def handle(self, transcript: str, lang: str, t0: float | None = None, *, forbid: tuple[str, ...] = (),
               **options: object) -> Report:
        """Note what is asked and what may not be done for it."""
        self.asked.append((transcript, tuple(forbid)))

        return Report(lang=lang, transcript=transcript, finished=True)


@pytest.fixture
def live() -> Iterator[Commands]:
    commands = Commands()
    commands.cloud = Planner()
    commands.page = commands.site = None
    commands.snapshot.app = {"pid": 71, "bundle_id": "test.local"}
    try:
        yield commands
    finally:
        commands.close()


def native_button(label: str, number: int = 5):
    return replace(button(label, number), in_web=False)


@pytest.mark.parametrize(("code", "text"), [
    ("es", "reproducí el video"), ("es", "reproducir el video desde el principio"), ("es", "reproducí este video"),
    ("es", "poné la presentación desde el comienzo"), ("es", "reproducilo desde el principio"),
    ("en", "play the video"), ("en", "play the video from the start"), ("en", "play it from the beginning"),
    ("en", "play the video again"), ("en", "press play"), ("en", "play the audio that is on screen"),
])
def test_what_is_in_front_and_names_no_play_button_is_left_to_the_planner(live: Commands, code: str, text: str) -> None:
    live.snapshot.add([native_button("Export")])

    report = live.finish(text, code)

    assert live.cloud.asked == [(text, ("open_url",))]
    assert not live.ex.lines and not report.error


@pytest.mark.parametrize(("code", "text"), [
    ("es", "reproducí la presentación"), ("es", "poné la canción"), ("es", "reproducilo"),
    ("en", "play the movie"), ("en", "play the slideshow please"),
])
def test_the_only_play_button_plays_it_with_nobody_asked(live: Commands, code: str, text: str) -> None:
    live.snapshot.add([native_button("Play"), native_button("Export", 6)])

    live.finish(text, code)

    assert live.ex.lines == ["press #5"] and not live.cloud.asked


@pytest.mark.parametrize("text", ["start the recording", "start from scratch"])
def test_what_starts_something_new_is_not_a_request_to_play_what_is_in_front(live: Commands, text: str) -> None:
    step, = live.router.parse(text, "en", final=True)

    assert step.control is None and not step.line


def test_with_no_planner_the_play_button_still_plays_from_the_start_what_it_can(live: Commands) -> None:
    live.cloud = None
    live.snapshot.add([native_button("Play")])

    live.finish("play the video from the start", "en")

    assert live.ex.lines == ["press #5"]


@pytest.mark.parametrize(("code", "text", "line"), [
    ("en", "play the video", "key player.resume"), ("en", "play it from the start", "key player.restart"),
    ("es", "reproducí el video", "key player.resume"), ("es", "reproducilo desde el principio", "key player.restart"),
])
def test_a_page_that_plays_a_video_is_told_with_its_own_key(live: Commands, code: str, text: str, line: str) -> None:
    live.page = live.site = VIDEO

    live.finish(text, code)

    assert live.ex.lines == [line] and not live.cloud.asked


def test_a_video_told_by_its_place_on_that_page_is_not_the_one_that_plays(live: Commands) -> None:
    live.page = live.site = VIDEO

    live.finish("play the video that is on the right", "en")

    assert not live.ex.lines and len(live.cloud.asked) == 1


@pytest.mark.parametrize("text", ["play the video", "play the video from the start"])
def test_a_list_of_videos_has_none_to_go_on_with(live: Commands, text: str) -> None:
    live.page = live.site = "https://www.youtube.com/results?search_query=jazz"

    live.finish(text, "en")

    assert not live.ex.lines and len(live.cloud.asked) == 1


@pytest.mark.parametrize(("code", "text", "query"), [
    ("en", "play the video of the moon landing", "moon+landing"), ("en", "play a video of jazz", "jazz"),
    ("es", "poné el video de la llegada a la luna", "llegada+a+la+luna"),
])
def test_a_video_with_a_title_is_still_searched(live: Commands, code: str, text: str, query: str) -> None:
    step, = live.router.parse(text, code, final=True)

    assert step.line and query in step.line and step.follow == 1
