import base64
from io import BytesIO

import pytest
from PIL import Image

from runtime.actions import parse
from runtime.fast import config
from runtime.look import Picture
from runtime.progress.screen import THUMBNAIL
from runtime.progress.tracker import UNVERIFIED, Progress
from runtime.session_types import Report
from runtime.snapshot import Snapshot


def _picture() -> Picture:
    image = Image.new("L", THUMBNAIL)
    image.paste(255, (2, 2, 6, 6))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    return Picture(f"data:image/png;base64,{data}", 1, *THUMBNAIL, 1.0)


def _pressed_without_a_new_picture() -> Progress:
    progress = Progress(Report("en", ""), [], None)
    snapshot = Snapshot({})
    action = parse("press #1")[0]
    assert progress.observe(snapshot, _picture())
    progress.applied(action, snapshot)
    progress.observe(snapshot)

    return progress


def test_a_line_inside_one_reply_is_not_a_failure_when_every_round_has_a_picture(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})

    progress = _pressed_without_a_new_picture()

    assert progress.report.error != UNVERIFIED


def test_a_sight_turn_that_cannot_be_seen_again_is_still_unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": False, "strict": True})

    progress = _pressed_without_a_new_picture()

    assert progress.report.error == UNVERIFIED
