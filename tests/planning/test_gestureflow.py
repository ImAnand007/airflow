from __future__ import annotations

import pytest

from runtime.actions import Action
from runtime.result import DONE, Result
from runtime.session import FrontContext, Report, Session
from runtime.snapshot import Snapshot
from tests.planning.test_progress import PicturePlanner
from tests.support.progress_fakes import Recorder
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request
from tests.vision.test_look import pixels_for, whiteboard


class Paint(Recorder):
    def __init__(self, pixels: WindowPixels, outcome: str) -> None:
        super().__init__()
        self.pixels = pixels
        self.outcome = outcome
        self.consent = True
        self.grabs_at_dispatch = 0

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Paint a change into the injected two-pixel-per-point window."""
        self.grabs_at_dispatch = self.pixels.grabs
        self.lines.append(action.line())
        if self.outcome == "revoke":
            self.consent = False
        if self.outcome == "stop":
            self.stop.set()
        if self.outcome == "target":
            self.pixels.image.paste("black", (980, 780, 1020, 820))
        if self.outcome == "away":
            self.pixels.image.paste("black", (300, 300, 480, 480))

        return Result(DONE, action.line())


class CanvasSession(Session):
    def __init__(self, line: str, outcome: str) -> None:
        snapshot = whiteboard()
        reader = PictureReader(snapshot)
        pixels = pixels_for(snapshot)
        executor = Paint(pixels, outcome)
        super().__init__(PicturePlanner([line, "done", "done"]), executor, reader, max_rounds=5,
                         settle_s=0.0, log=lambda _: None, watch_factory=lambda: None)
        self.picture_request = picture_request(reader, pixels, lambda: executor.consent)

    def _front_context(self) -> FrontContext:
        return FrontContext(BOARD.url)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None


@pytest.mark.parametrize("line", ["press #1 400 300", "drag #1 80 80 400 300"])
@pytest.mark.parametrize("same_turn", [False, True])
@pytest.mark.parametrize("outcome", ["target", "away", "stop", "revoke"])
def test_gesture_completion_uses_fresh_authorized_evidence(line: str, same_turn: bool, outcome: str) -> None:
    session = CanvasSession(line + ("\ndone" if same_turn else ""), outcome)
    report = session.handle("Orion", "en")
    assert session.ex.lines == [line]
    assert report.finished == (outcome == "target")
    assert report.finished or report.error or report.stopped
    assert session.ex.grabs_at_dispatch >= 2
    if outcome in {"revoke", "stop"}:
        assert session.ex.pixels.grabs == session.ex.grabs_at_dispatch
        assert report.pictures == 1
        assert len(session.brain.histories) == 1
    if outcome == "target":
        assert session.ex.pixels.grabs > session.ex.grabs_at_dispatch
        assert report.pictures == (1 if same_turn else 2)
