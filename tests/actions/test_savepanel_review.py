from __future__ import annotations

import time

import tests.support.axfakes as F
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.result import FAILED, STOPPED
from runtime.safety import AllowAll
from runtime.savepanel import LocalFiles, SavePanel, message
from runtime.snapshot import Element, Snapshot
from tests.support.savefakes import APP, FOLDER, Files, Reader, Scene, saved


def panel(files: Files, language: str = "en") -> SavePanel:
    return SavePanel(object(), lambda combo: True, lambda text: True, lambda: False,
                     language=language, files=files)


def test_the_name_field_is_the_one_the_panel_names_however_the_fields_are_ordered():
    scene = Scene()
    search = Element(1, "AXTextField", "textfield", "Search", focused=True, handle="search")
    name = Element(2, "AXTextField", "textfield", "Save As", focused=True, handle="name")
    snapshot = Snapshot(app=dict(APP), dialog="sheet", elements=[search, name])

    assert scene.panel(Files())._name_field(snapshot) is name


def test_a_focused_field_with_no_name_of_its_own_is_still_the_name_field():
    scene = Scene()
    search = Element(1, "AXTextField", "textfield", "Search", focused=True, handle="search")
    snapshot = Snapshot(app=dict(APP), dialog="sheet", elements=[search])

    assert scene.panel(Files())._name_field(snapshot) is search


def test_a_protected_field_stops_the_flow_with_the_name_untyped():
    scene = Scene(steal_after="folder", steal_to="password")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "focus_lost")
    assert scene.typed == [FOLDER]
    assert scene.pressed.count("enter") == 1


def test_a_focus_that_is_not_a_field_stops_the_flow_with_nothing_typed():
    scene = Scene(steal_after="folder", steal_to="save")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "focus_lost")
    assert scene.typed == [FOLDER]
    assert scene.pressed.count("enter") == 1


def test_a_folder_the_panel_does_not_take_is_caught_by_the_file_not_writing():
    scene = Scene(reject_folder=True)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "not_written")


def test_a_written_file_is_judged_by_wall_clock_time(tmp_path):
    path = tmp_path / "nota.txt"
    path.write_text("x")

    assert abs(panel(Files()).now() - time.time()) < 5.0

    files = LocalFiles()
    assert files.written_since(str(path), time.time() - 1.0) is True
    assert files.written_since(str(path), time.time() + 60.0) is False


def test_a_stop_after_the_panel_leaves_everything_untyped():
    scene = Scene(stop_after="panel")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == STOPPED
    assert scene.typed == []


def test_the_key_sender_presses_nothing_once_stopped():
    executor = Executor(Reader(F.CountingAX(Scene().nodes)), AllowAll())
    executor.stop.set()

    assert executor._press("escape") is False


def test_a_failure_comes_back_in_the_persons_language():
    scene = Scene()

    result = scene.panel(Files(), language="es").save(parse_line('save "/etc/nota.txt"'))

    assert result.detail == message("es", "outside_home")
    assert result.detail != message("en", "outside_home")
