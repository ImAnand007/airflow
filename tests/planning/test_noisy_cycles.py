import base64
from io import BytesIO

import pytest
from PIL import Image

from runtime.actions import parse
from runtime.look import Picture
from runtime.progress.screen import THUMBNAIL
from runtime.progress.tracker import STUCK, Progress
from runtime.session_types import Report
from runtime.snapshot import Snapshot


def _picture(step: int, side: int) -> Picture:
    image = Image.new("L", THUMBNAIL)
    image.paste(255, (step, 2, step + side, 2 + side))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    return Picture(f"data:image/png;base64,{data}", 1, *THUMBNAIL, 1.0)


@pytest.mark.parametrize("line", ["press #1", "key right", "scroll down"])
def test_a_moving_speck_cannot_keep_repeated_actions_alive(line: str) -> None:
    progress = Progress(Report("en", ""), [], None)
    snapshot = Snapshot({})
    action = parse(line)[0]
    assert progress.observe(snapshot, _picture(0, 1))

    for step in range(1, 4):
        assert progress.can_run(action)
        progress.applied(action, snapshot)
        progress.observe(snapshot, _picture(step, 1))

    assert progress.report.error == STUCK
    assert not progress.report.finished


def test_real_drawing_changes_continue_to_earn_turns() -> None:
    progress = Progress(Report("en", ""), [], None)
    snapshot = Snapshot({})
    action = parse("key right")[0]
    assert progress.observe(snapshot, _picture(0, 4))

    for step in range(1, 10):
        assert progress.can_run(action)
        progress.applied(action, snapshot)
        assert progress.observe(snapshot, _picture(step * 4, 4))
        assert progress.has_new_effect
