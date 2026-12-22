from __future__ import annotations

from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, STALE, Executor
from runtime.safety import AllowAll
from tests.actions.test_glides import (
    FakeReader,
    RecordingInput,
    VirtualOverlay,
    isolated_state,
    snapshot,
)

__all__ = ["isolated_state"]


def test_a_double_click_does_not_click_when_the_target_moves_after_the_glide() -> None:
    target = Element(id=1, role="AXRow", kind="row", label="file.txt",
                     frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt",
                                 "AXPosition": [100.0, 100.0], "AXSize": [300.0, 20.0]}})
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["row"].update(AXPosition=[100.0, 400.0])

    result = executor.run(parse_line("open #1"), snapshot(target), "en")

    assert result.status == STALE
    assert recording.clicks == []


def test_focus_fallback_does_not_click_when_the_target_moves_after_the_glide() -> None:
    field = Element(id=1, role="AXTextField", kind="textfield", label="Nota",
                    frame=[100.0, 100.0, 200.0, 30.0], handle="field")
    reader = FakeReader({"field": {"AXRole": "AXTextField", "AXTitle": "Nota", "AXValue": "",
                                   "AXPosition": [100.0, 100.0], "AXSize": [200.0, 30.0]}})
    reader.ax.refuse_focus = True
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["field"].update(AXPosition=[100.0, 300.0])

    result = executor.run(parse_line('type #1 "hola"'), snapshot(field), "en")

    assert result.status == STALE
    assert recording.clicks == []


def test_a_drag_does_not_start_when_the_source_moves_after_the_glide() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    reader = FakeReader({
        "source": {"AXRole": "AXButton", "AXTitle": "uno", "AXPosition": [100.0, 100.0], "AXSize": [40.0, 20.0]},
        "target": {"AXRole": "AXButton", "AXTitle": "dos", "AXPosition": [300.0, 200.0], "AXSize": [60.0, 40.0]},
    })
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["source"].update(AXPosition=[100.0, 400.0])

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == STALE
    assert recording.drags == []


def test_a_drag_does_not_drop_when_the_destination_moves_after_the_glide() -> None:
    source = Element(id=1, role="AXButton", kind="button", label="uno",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="source")
    target = Element(id=2, role="AXButton", kind="button", label="dos",
                     frame=[300.0, 200.0, 60.0, 40.0], handle="target")
    reader = FakeReader({
        "source": {"AXRole": "AXButton", "AXTitle": "uno", "AXPosition": [100.0, 100.0], "AXSize": [40.0, 20.0]},
        "target": {"AXRole": "AXButton", "AXTitle": "dos", "AXPosition": [300.0, 200.0], "AXSize": [60.0, 40.0]},
    })
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: reader.ax.nodes["target"].update(AXPosition=[520.0, 200.0])

    result = executor.run(parse_line("drag #1 #2"), snapshot(source, target), "en")

    assert result.status == STALE
    assert recording.drags == []


def test_a_double_click_checks_the_live_hit_after_the_glide() -> None:
    target = Element(id=1, role="AXRow", kind="row", label="file.txt",
                     frame=[100.0, 100.0, 300.0, 20.0], handle="row")
    reader = FakeReader({"row": {"AXRole": "AXRow", "AXTitle": "file.txt"}})
    reader.ax.hit = "row"
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    recording.on_glide = lambda: setattr(reader.ax, "hit", "other")

    result = executor.run(parse_line("open #1"), snapshot(target), "en")

    assert result.status == STALE
    assert recording.clicks == []


def test_a_point_click_does_not_click_when_the_front_app_changes_during_the_ring() -> None:
    target = Element(id=1, role="AXButton", kind="button", label="Board",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="board")
    reader = FakeReader({"board": {"AXRole": "AXButton", "AXTitle": "Board",
                                   "AXPosition": [100.0, 100.0], "AXSize": [40.0, 20.0]}})
    recording = RecordingInput()
    overlay = VirtualOverlay()
    executor = Executor(reader, AllowAll(), input_device=recording, overlay=overlay)
    overlay.on_ring = lambda: reader.app.update({"pid": 8, "bundle_id": "com.example.other"})

    result = executor._do_point(parse_line("press #1 10 10"), target, snapshot(target), None)

    assert result.status == STALE
    assert recording.clicks == []


def test_a_point_click_rechecks_the_content_after_the_ring() -> None:
    from runtime.pointwords import Under

    target = Element(id=1, role="AXButton", kind="button", label="Board",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="board")
    reader = FakeReader({"board": {"AXRole": "AXButton", "AXTitle": "Board", "AXFrame": target.frame}})
    recording = RecordingInput()
    overlay = VirtualOverlay()

    def read_point(*args: object) -> Under:
        return Under(readable=True, inside=True, words="Delete" if overlay.rings else "Board", name="")

    executor = Executor(reader, AllowAll(), read_point=read_point, input_device=recording, overlay=overlay)
    result = executor.run(parse_line("press #1 10 10"), snapshot(target), "en")

    assert overlay.rings and result.status == STALE and recording.clicks == []


def test_a_point_click_with_a_drawn_cursor_is_read_when_judged_and_right_before_the_click() -> None:
    from runtime.pointwords import Under

    target = Element(id=1, role="AXButton", kind="button", label="Board",
                     frame=[100.0, 100.0, 40.0, 20.0], handle="board")
    reader = FakeReader({"board": {"AXRole": "AXButton", "AXTitle": "Board", "AXFrame": target.frame}})
    recording, reads = RecordingInput(), []

    def read_point(*args: object) -> Under:
        reads.append(args)
        return Under(readable=True, inside=True, words="Board", name="")

    executor = Executor(reader, AllowAll(), read_point=read_point, input_device=recording, overlay=VirtualOverlay())
    result = executor.run(parse_line("press #1 10 10"), snapshot(target), "en")

    assert result.status == DONE and len(recording.clicks) == 1 and len(reads) == 2
