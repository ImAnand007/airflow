from __future__ import annotations

from collections.abc import Iterator

from runtime.actions import Action
from runtime.progress.messages import NO_EFFECT
from runtime.result import DONE, Result
from runtime.snapshot import Snapshot
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, pixels_for, whiteboard
from tests.vision.test_visual_dispatch import LocalSession


class QuietWatch:
    """The watch of an app that reports nothing, however its page is drawn."""

    alive = True

    def changed_since(self, mark: int) -> bool:
        return False


class DrawingHands(Hands):
    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        """Draw on the page what a key moves."""
        self.draw(300 + 100 * len(self.ran))
        self.ran.append(action.line())

        return Result(DONE, action.line())

    def draw(self, left: int) -> None:
        """Paint one patch of the canvas."""
        self.pixels.image.paste("black", (left, 300, left + 90, 480))


class Watched(LocalSession):
    def _listen(self, snap: Snapshot | None, front: bool = False) -> tuple[QuietWatch, int]:
        return QuietWatch(), 0

    def _read_front(self, heard: object) -> Snapshot:
        return whiteboard()


def watched(planner: Planner) -> Watched:
    window = whiteboard()
    pixels, reader = pixels_for(window), PictureReader(window)
    session = Watched(planner, DrawingHands(pixels), reader, log=lambda *_: None,
                      watch_factory=lambda: None, settle_s=0)
    session.picture_request = picture_request(reader, pixels, lambda: True)

    return session


def test_a_key_that_redraws_a_page_in_silence_is_shown_in_the_next_picture() -> None:
    planner = Planner(["key left", "key left", "key left", "done"])

    report = watched(planner).handle("play", "en")

    assert len({turn["picture"] for turn in planner.turns}) == 4
    assert NO_EFFECT not in str([turn["history"] for turn in planner.turns])
    assert report.finished and not report.error


def test_a_look_shows_what_a_page_drew_in_silence() -> None:
    class Looking(Planner):
        def plan(self, *args: object, picture: str | None = None, **kwargs: object) -> Iterator[Action]:
            """Let the page draw by itself after the planner was shown it."""
            session.ex.draw(300)
            yield from super().plan(*args, picture=picture, **kwargs)

    planner = Looking(["look", "done"])
    session = watched(planner)

    session.handle("tell me who won", "en")

    before, after = (turn["picture"] for turn in planner.turns)
    assert before and after and before != after
