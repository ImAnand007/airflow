from __future__ import annotations

import os
import time
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

import tests.support.axfakes as F
from runtime import host, savechecks, savedialog
from runtime.actions import parse_line
from runtime.binding import Binding
from runtime.executor import Executor
from runtime.host.mac import MacHost
from runtime.result import DONE, FAILED, STOPPED
from runtime.safety import AllowAll
from runtime.savepanel import LocalFiles, SavePanel, message, panel_failure
from runtime.snapshot import Element, Snapshot
from tests.support.savefakes import APP, DOCUMENT, FOLDER, ORIGINAL, Files, Reader, Scene, saved


def panel(files: Files, language: str = "en") -> SavePanel:
    return SavePanel(object(), lambda combo: True, lambda text: True, lambda: False,
                     language=language, files=files)


@pytest.fixture
def mac_panel() -> Iterator[None]:
    """The names the macOS adapter gives the panel's fields, whatever platform the tests run on."""
    host.set_host(MacHost())
    yield
    host.set_host(None)


def test_the_name_field_is_the_one_the_panel_names_however_the_fields_are_ordered(mac_panel):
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

    assert result.status == FAILED and result.detail == panel_failure("en", "focus_lost", True)
    assert scene.typed == [FOLDER]
    assert scene.pressed.count("enter") == 1
    assert scene.panel_open is False


def test_a_focus_that_is_not_a_field_stops_the_flow_with_nothing_typed():
    scene = Scene(steal_after="folder", steal_to="save")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "focus_lost", True)
    assert scene.typed == [FOLDER]
    assert scene.pressed.count("enter") == 1


def test_a_window_that_takes_the_keyboard_midway_is_never_typed_into():
    scene = Scene(steal_window=True)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "focus_lost", True)
    assert scene.typed == []
    assert scene.nodes["other field"]["AXValue"] == ""


def test_a_folder_the_panel_does_not_take_is_caught_before_the_file_is_written():
    scene = Scene(reject_folder=True)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "folder_lost", True)
    assert scene.pressed.count("enter") == 1
    assert scene.panel_open is False


def test_a_name_the_panel_rewrites_is_caught_before_the_file_is_written():
    scene = Scene(rewrite="otra.txt")
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == FAILED and result.detail == panel_failure("en", "name_changed", True)
    assert scene.pressed.count("enter") == 1


def test_a_long_name_the_app_extends_is_still_reported_as_written():
    name = "n" * 90 + ".txt"
    written = os.path.join(FOLDER, name + ".rtf")
    scene = Scene(extension=".rtf")
    files = Files(folders={FOLDER}, written={written: 2000.0})

    result = saved(scene, files, path=os.path.join("~/Documents", name))

    assert result.status == DONE and result.detail == written


def test_a_document_whose_file_the_app_does_not_report_is_saved_as_not_in_place():
    scene = Scene(document=ORIGINAL, document_missing=True)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.in_place == [] and scene.element_pressed == ["save as item"]


def test_a_file_at_the_path_the_app_extends_is_not_replaced():
    scene = Scene(extension=".rtf", replace=True)
    written = DOCUMENT + ".rtf"
    files = Files(folders={FOLDER}, files={written}, written={written: 2000.0})

    result = saved(scene, files)

    assert result.status == FAILED and "already exists" in result.detail
    assert scene.pressed.count("enter") == 2


def test_a_dialog_that_does_not_name_the_file_is_never_answered():
    scene = Scene(modal=True)
    files = Files(folders={FOLDER}, files={DOCUMENT}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == FAILED
    assert result.detail == (f'{message("en", "panel_stuck")}: "the file could not be written / OK" '
                             f'({message("en", "open")})')
    assert scene.modal_default == 0


def test_a_stop_during_the_document_read_presses_no_menu_entry():
    scene = Scene(document=ORIGINAL, stop_on="AXDocument")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == STOPPED and scene.element_pressed == []


def test_a_panel_that_hides_the_extension_still_holds_the_name_asked_for():
    assert savechecks.name_matches("nota", "nota.txt") is True
    assert savechecks.name_matches("nota.txt", "nota.txt") is True
    assert savechecks.name_matches("otra.txt", "nota.txt") is False


def test_a_panel_that_shows_only_a_folder_name_is_not_judged_by_it():
    popup = Element(1, "AXPopUpButton", "popup", "Where", value="Documents", handle="where")
    bar = Element(2, "AXTextField", "textfield", "Path", value="/Users/x/Documents", handle="bar")

    assert savechecks.shows_folder(Snapshot(app=dict(APP), elements=[popup]), FOLDER) is True
    assert savechecks.shows_folder(Snapshot(app=dict(APP), elements=[bar]), FOLDER) is True


def test_a_written_file_is_judged_by_wall_clock_time(tmp_path):
    path = tmp_path / "nota.txt"
    path.write_text("x")

    assert abs(panel(Files()).now() - time.time()) < 5.0
    assert abs(panel(Files()).wall_clock() - time.time()) < 5.0

    files = LocalFiles()
    assert files.written_since(str(path), time.time() - 1.0) is True
    assert files.written_since(str(path), time.time() + 60.0) is False


def test_the_file_write_is_checked_against_the_wall_clock_the_action_began():
    scene = Scene()
    scene.clock.time = 5000.0
    files = Files(folders={FOLDER}, written={DOCUMENT: 1000.0})
    panel = SavePanel(Reader(scene.ax), scene.press, scene.type_text, scene.stop, files=files,
                      sleep=scene.clock.sleep, now=scene.clock.now, wall_clock=lambda: 1000.0)

    result = panel.save(parse_line('save "~/Documents/nota.txt"'))

    assert result.status == DONE and result.detail == DOCUMENT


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


def test_an_extension_the_app_adds_without_showing_it_is_found_and_reported():
    result = saved(Scene(), Files(folders={FOLDER}, written={f"{DOCUMENT}.rtf": 2000.0}))

    assert result.status == DONE and result.detail == f"{DOCUMENT}.rtf"


def test_only_a_real_extension_of_the_name_counts_as_the_file(tmp_path):
    for name in ("note.txt", "note.txt.rtf", "note.txt.sb-1a2b-x9", "note.txt.old.rtf", "notes.txt"):
        (tmp_path / name).write_text("text")

    assert LocalFiles().extended(str(tmp_path / "note.txt")) == [str(tmp_path / "note.txt.rtf")]
    assert LocalFiles().extended(str(tmp_path / "missing" / "note.txt")) == []


@pytest.mark.parametrize(("identifier", "dialog", "is_panel"), [
    ("saveAsNameTextField", "sheet", True), ("search", "sheet", False), ("saveAsNameTextField", "", False),
])
def test_only_the_panel_that_saves_a_file_is_told_as_one(mac_panel, identifier: str, dialog: str, is_panel: bool):
    reader = SimpleNamespace(ax=SimpleNamespace(attr=lambda handle, name: identifier))
    field = Element(1, "AXTextField", "textfield", "", focused=True, handle="field")

    assert savedialog.is_save_panel(reader, Snapshot(app=dict(APP), dialog=dialog, elements=[field])) is is_panel


@pytest.mark.parametrize(("identifier", "dialog", "is_chooser"), [
    ("open-panel", "dialog", True), ("save-panel", "dialog", False), ("open-panel", "", False),
])
def test_only_the_panel_that_opens_a_file_is_told_as_a_chooser(mac_panel, identifier: str, dialog: str,
                                                                 is_chooser: bool):
    reader = SimpleNamespace(ax=SimpleNamespace(attr=lambda handle, name: identifier))
    snapshot = Snapshot(app=dict(APP), dialog=dialog, binding=Binding("panel"))

    assert savedialog.is_file_chooser(reader, snapshot) is is_chooser
