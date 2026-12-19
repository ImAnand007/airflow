from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime.actions import Action
from runtime.activity import MAXIMUM_AGE_IN_SECONDS, Activity
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, Result
from runtime.fast import BRAIN, WAIT, Router
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report

GAME = "https://example.com/game"
VIDEO = "https://www.youtube.com/watch?v=one"


def button(label: str, number: int = 1) -> Element:
    """Build a visible page button."""
    return Element(number, "AXButton", "button", label, handle=object(), in_web=True, frame=[1, 2, 10, 20])


class RulesOnlySession:
    def __init__(self, screen: "Commands") -> None:
        self.screen = screen
        self.reader = self
        self.ax = self
        self.brain = object()

    def handle(self, transcript: str, lang: str, t0: float | None = None, **options: object) -> Report:
        """Fail if a local control request escapes to the selector."""
        raise AssertionError("unexpected selector fallback for a local control")

    def front(self) -> dict[str, str | int]:
        """Return the current application, including process changes."""
        return self.screen.snapshot.app.copy()

    def app_element(self, pid: int) -> int:
        """Use the process number as the application handle."""
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        """Expose the focused window and its document through the binding interface."""
        if name == "AXFocusedWindow" and handle == self.front()["pid"]:
            return self.screen.number
        if name == "AXChildren" and handle == self.screen.number:
            return [self.screen.document]

        return None

    def attr(self, handle: object, name: str) -> object:
        """Return the current page and window identifiers."""
        if name == "AXWindowNumber" and handle == self.screen.number:
            return self.screen.number
        if name == "AXURL" and handle == self.screen.document:
            return self.screen.page

        return None


class Recorder:
    dry_run = False

    def __init__(self, screen: "Commands") -> None:
        self.screen = screen
        self.stop = StopFlag()
        self.lines: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True) -> Result:
        """Collect action lines without driving the computer."""
        if action.verb == "press":
            assert snap is not None and action.target is not None and snap.get(action.target) is not None
            self.screen.page = snap.get(action.target).href or self.screen.page
        if action.verb == "open_url":
            assert action.text
            self.screen.page = action.text
            self.screen.document = object()
        self.lines.append(action.line())
        already_fullscreen = snap and any(e.label == "Exit full screen (f)" for e in snap.elements)
        if action.text == "player.fullscreen" and already_fullscreen:
            return Result(DONE, action.line(), "the player is already fullscreen")
        return Result(DONE, action.line())


class Commands(LiveCommand):
    def __init__(self) -> None:
        self.snapshot = Snapshot({"pid": 71, "bundle_id": "com.apple.Safari"}, window="Test")
        self.page = GAME
        self.document = object()
        self.number = 4
        router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)
        super().__init__(RulesOnlySession(self), Recorder(self), router=router, log=lambda *args: None,
                         decide=lambda note: None, forget=lambda: 0)
        self.site = self.page

    def _front_url(self) -> str:
        return self.page

    def _read_front(self, menus: bool) -> Snapshot:
        return replace(self.snapshot, binding=Binding(self.number, (0,), self.document, self.page))

    def _read_fresh(self) -> Snapshot:
        return self._read_front(menus=False)

    def _settle(self, timeout: float = 5.0) -> str:
        self._drain()
        return ""


@pytest.fixture
def commands() -> Iterator[Commands]:
    """Release the action thread after each simulated command."""
    live = Commands()
    try:
        yield live
    finally:
        live.close()


@pytest.mark.parametrize("language, phrase, target", [
    ("es", "tocá la X", 7), ("es", "cerrá la ventanita", 7), ("es", "hacer clic en la cruz", 7),
    ("es", "hacé click en la X", 7), ("en", "click the X", 7), ("en", "close the popup", 7),
    ("es", "dale play", 6), ("es", "tocar el botón jugar", 6), ("es", "play", 6), ("es", "apretá play", 6),
    ("en", "play", 6),
])
def test_close_and_play_choose_page_buttons(commands: Commands, language: str, phrase: str, target: int) -> None:
    commands.snapshot.add([button("Jugar", 6), button("Close", 7), Element(8, "AXLink", "link", "X", in_web=True)])

    commands.finish(phrase, language)

    assert commands.ex.lines == [f"press #{target}"]


def test_bare_play_never_launches_the_media_app(commands: Commands) -> None:
    commands.finish("play", "en")

    assert commands.ex.lines == []


@pytest.mark.parametrize("phrase, label", [("click the X", "Close"), ("play", "Play")])
def test_ambiguous_controls_never_guess_or_fall_back(commands: Commands, phrase: str, label: str) -> None:
    commands.snapshot.add([button(label), button(label, 2)])

    report = commands.finish(phrase, "en")

    assert report.error
    assert not commands.ex.lines


def test_close_rejects_site_links_and_window_controls(commands: Commands) -> None:
    commands.snapshot.add([Element(5, "AXButton", "button", "Close", subrole="AXCloseButton"),
                           Element(6, "AXLink", "link", "X", in_web=True, href="https://x.com")])

    commands.finish("click X", "en")

    assert commands.ex.lines == []


def test_explicit_navigation_stays_navigation(commands: Commands) -> None:
    commands.finish("abrí X", "es")

    assert commands.ex.lines == ['open_url "https://x.com"']


def test_press_requests_never_allow_a_model_to_open_an_app_or_site(commands: Commands) -> None:
    step, = commands.router.parse("press GitHub", "en", final=True)
    forbidden, permit = commands._clause_forbid(step)

    assert {"open_url", "open_path", "open_app"} <= set(forbidden)
    assert permit is None


def test_the_same_button_is_resolved_again_in_the_same_page(commands: Commands) -> None:
    commands.snapshot.add([button("Plus", 9)])
    commands.finish("click Plus", "en")
    commands.start()
    commands.snapshot = Snapshot(commands.snapshot.app, window="Test", elements=[button("Plus", 3)])

    commands.finish("click the same button", "en")

    assert commands.ex.lines == ["press #9", "press #3"]


@pytest.mark.parametrize("change", ["page", "window", "tab", "app", "target", "private", "history"])
def test_a_reference_cannot_follow_the_button_elsewhere(commands: Commands, change: str) -> None:
    if change == "private":
        commands.page = "https://mail.google.com"
    commands.snapshot.add([button("Plus")])
    commands.finish("click Plus", "en")
    commands.start()
    if change == "page":
        commands.page += "/other"
    if change == "window":
        commands.number += 1
    if change == "tab":
        commands.document = object()
    if change == "app":
        commands.snapshot.app["pid"] += 1
    if change == "target":
        commands.snapshot.elements[0].label = "Minus"
    if change == "history":
        commands.clear_history()

    commands.finish("apretá el mismo botón", "es")

    assert commands.ex.lines == ["press #1"]


def test_a_reference_expires_even_if_the_page_has_not_changed(commands: Commands) -> None:
    now = 0.0
    commands.activity = Activity(clock=lambda: now)
    commands.snapshot.add([button("Plus")])
    commands.finish("click Plus", "en")
    commands.start()
    now += MAXIMUM_AGE_IN_SECONDS + 1

    commands.finish("click it again", "en")

    assert commands.ex.lines == ["press #1"]


def test_an_explicit_button_takes_priority_over_recent_activity(commands: Commands) -> None:
    commands.snapshot.add([button("Plus"), button("Minus", 2)])
    commands.finish("click Plus", "en")
    commands.start()

    commands.finish("click Minus", "en")

    assert commands.ex.lines == ["press #1", "press #2"]


@pytest.mark.parametrize("phrase, language", [("poné pantalla completa", "es"), ("full screen and full screen", "en")])
def test_fullscreen_runs_once_after_partials(commands: Commands, phrase: str, language: str) -> None:
    commands.site = commands.page = VIDEO
    commands.update("pantalla completa", "es")
    commands.update("pantalla completa", "es")
    assert not commands.submitted

    report = commands.finish(phrase, language)

    assert commands.ex.lines == ["key player.fullscreen"]
    assert not report.misfires


@pytest.mark.parametrize("change", ["video", "window", "tab"])
def test_fullscreen_stays_on_the_original_player(commands: Commands, change: str) -> None:
    commands.site = commands.page = VIDEO
    commands.update("full screen", "en")
    if change == "video":
        commands.page = "https://www.youtube.com/watch?v=two"
    if change == "window":
        commands.number += 1
    if change == "tab":
        commands.document = object()

    report = commands.finish("full screen", "en")

    assert report.error
    assert not commands.ex.lines


@pytest.mark.parametrize("change, calls", [("manual exit", 2), ("video", 2), ("delayed label", 1)])
def test_only_a_pending_toggle_suppresses_fullscreen(commands: Commands, change: str, calls: int) -> None:
    commands.site = commands.page = VIDEO
    commands.snapshot.add([button("Exit full screen (f)" if change == "manual exit" else "Full screen (f)")])
    commands.finish("full screen", "en")
    commands.start()
    commands.snapshot.elements[0].label = "Full screen (f)"
    if change == "video":
        commands.site = commands.page = "https://www.youtube.com/watch?v=two"

    commands.finish("pantalla completa", "es")

    assert commands.ex.lines == ["key player.fullscreen"] * calls


@pytest.mark.parametrize("phrase", ["play jazz and full screen", "search jazz and play the first one and full screen"])
def test_fullscreen_follows_the_selected_search_result(commands: Commands, phrase: str) -> None:
    commands.site = commands.page = "https://www.youtube.com"
    commands.snapshot.add([Element(3, "AXLink", "link", "A long title for the first result", in_web=True, href=VIDEO)])

    commands.finish(phrase, "en")

    assert commands.ex.lines == ['open_url "https://www.youtube.com/results?search_query=jazz"',
                                 "press #3", "key player.fullscreen"]


@pytest.mark.parametrize("language, phrase", [
    ("en", "play 2048 until there is a 128"), ("es", "jugá al 2048 hasta que haya un 128"),
])
def test_an_observable_goal_stays_whole_for_the_planner(commands: Commands, language: str, phrase: str) -> None:
    partial, = commands.router.parse(phrase, language, site=GAME, quiet_ms=500)
    final, = commands.router.parse(phrase, language, site=GAME, final=True)

    assert partial.status == WAIT
    assert final.status == BRAIN and not final.line and not final.recipe
    assert commands.router.is_task([final], phrase, language)
