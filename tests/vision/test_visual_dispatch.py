from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.session_types import Report
from tests.support.vision_capture import PictureReader, picture_request
from tests.vision.test_look import Hands, Planner, SilentSession, named_window, pixels_for


class LocalSession(SilentSession):
    def _write(self, report: Report) -> None:
        """Keep synthetic command reports in memory."""


@pytest.mark.parametrize("changed_target", [True, False])
def test_only_motion_over_the_planned_button_triggers_a_replan(changed_target: bool) -> None:
    snapshot = named_window()
    pixels = pixels_for(snapshot)
    reader = PictureReader(snapshot)
    hands = Hands(pixels)

    class MovingPlanner(Planner):
        def plan(self, *args: object, picture: str | None = None, **kwargs: object) -> Iterator[Action]:
            """Change the pixels after the planner has seen the window."""
            box = (20, 20, 80, 80) if changed_target else (900, 900, 960, 960)
            pixels.image.paste("black", box)
            yield from super().plan(*args, picture=picture, **kwargs)

    planner = MovingPlanner(["press #1", "done"])
    session = LocalSession(planner, hands, reader, log=lambda *_: None, watch_factory=lambda: None, settle_s=0)
    session.picture_request = picture_request(reader, pixels, lambda: True)

    report = session.handle("press the first control", "en")

    assert planner.turns[0]["picture"] is not None
    assert report.stale_dropped == int(changed_target)
    assert hands.ran == ([] if changed_target else ["press #1"])
    assert len(planner.turns) == 2
    if changed_target:
        assert planner.turns[1]["picture"] != planner.turns[0]["picture"]
