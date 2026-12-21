from __future__ import annotations

import tests.support.axfakes as F
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.result import DONE, FAILED, STOPPED
from runtime.safety import AllowAll
from runtime.savepanel import message
from runtime.snapshot import Element, Snapshot
from tests.support.savefakes import (APP, DOCUMENT, FOLDER, ORIGINAL, Files, RaceFiles, Reader, Scene,
                                     document_window, panel_window, saved, window_with_menus)

PANEL_KEYS = ["cmd+shift+s", "cmd+shift+g", "enter", "cmd+a", "enter"]


def test_a_document_is_saved_through_the_panel_to_the_given_path():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.typed == [FOLDER, "nota.txt"]
    assert scene.pressed == PANEL_KEYS


def test_an_already_named_document_is_saved_as_and_the_original_is_not_written():
    scene = Scene(original=ORIGINAL)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.in_place == []


def test_the_name_field_is_emptied_before_the_file_name_is_typed():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    saved(scene, files)

    assert scene.pressed[:3] == ["cmd+shift+s", "cmd+shift+g", "enter"]
    assert "cmd+a" in scene.pressed


def test_a_panel_that_never_appears_fails_with_what_blocked():
    scene = Scene(panel=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "no_panel")
    assert scene.typed == []


def test_a_panel_without_a_name_field_fails_with_what_blocked():
    scene = Scene(name_field=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "no_name_field")
    assert scene.typed == []


def test_an_existing_file_at_the_named_path_is_replaced():
    scene = Scene(replace=True)
    files = Files(folders={FOLDER}, files={DOCUMENT}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == f"replaced {DOCUMENT}"
    assert scene.pressed[-1] == "enter"


def test_a_file_that_appears_while_the_panel_is_open_is_replaced():
    scene = Scene(replace=True)
    files = RaceFiles(DOCUMENT, folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == f"replaced {DOCUMENT}"


def test_a_replace_prompt_for_a_path_that_does_not_exist_is_not_answered():
    scene = Scene(replace=True)
    files = Files(folders={FOLDER})

    result = saved(scene, files)

    assert result.status == FAILED and result.detail == message("en", "panel_stuck")
    assert scene.pressed.count("enter") == 2


def test_a_panel_already_open_is_used_instead_of_failing():
    scene = Scene(open_panel=True)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = scene.panel(files).save(parse_line('save "~/Documents/nota.txt"'), panel_window())

    assert result.status == DONE and result.detail == DOCUMENT
    assert "cmd+shift+s" not in scene.pressed


def test_a_panel_the_shortcut_does_not_open_is_opened_from_the_apps_save_menu():
    scene = Scene(shortcut_opens=False)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = scene.panel(files).save(parse_line('save "~/Documents/nota.txt"'), window_with_menus(scene))

    assert result.status == DONE and result.detail == DOCUMENT
    assert "cmd+shift+s" in scene.pressed


def test_a_panel_that_neither_the_shortcut_nor_the_menu_opens_says_what_was_tried():
    scene = Scene(panel=False)

    result = scene.panel(Files(folders={FOLDER})).save(parse_line('save "~/Documents/nota.txt"'),
                                                       window_with_menus(scene))

    assert result.status == FAILED and result.detail == message("en", "no_panel_menu")


def test_a_path_outside_the_home_folder_is_refused_with_the_path_policy_wording():
    scene = Scene()

    result = saved(scene, Files(), path="/etc/nota.txt")

    assert result.status == FAILED and result.detail == message("en", "outside_home")
    assert scene.pressed == []


def test_a_folder_that_is_not_there_fails_with_what_blocked():
    scene = Scene()

    result = saved(scene, Files())

    assert result.status == FAILED and result.detail == message("en", "no_folder")
    assert scene.pressed == []


def test_a_file_that_was_not_written_fails_with_what_blocked():
    scene = Scene()

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "not_written")
    assert "nota.txt" in scene.typed


def test_a_panel_that_does_not_close_fails_with_what_blocked():
    scene = Scene(closes=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "panel_stuck")
    assert scene.pressed[-1] == "enter"


def test_no_document_in_front_fails_before_the_panel_is_asked_for():
    scene = Scene()

    result = scene.panel(Files(folders={FOLDER})).save(parse_line('save "~/Documents/nota.txt"'),
                                                       Snapshot(app=dict(APP)))

    assert result.status == FAILED and result.detail == message("en", "no_document")
    assert scene.pressed == []


def test_a_dialog_already_open_fails_before_the_shortcut_is_sent():
    scene = Scene()

    result = scene.panel(Files(folders={FOLDER})).save(
        parse_line('save "~/Documents/nota.txt"'),
        Snapshot(app=dict(APP), dialog="sheet", elements=[Element(1, "AXButton", "button", "Save")]))

    assert result.status == FAILED and result.detail == message("en", "dialog_open")
    assert scene.pressed == []


def test_a_stopped_action_reports_stopped():
    scene = Scene(panel=False)

    result = scene.panel(Files(folders={FOLDER}), stop=lambda: True).save(
        parse_line('save "~/Documents/nota.txt"'), document_window())

    assert result.status == STOPPED


def test_the_executor_dispatches_a_save_line_to_the_panel():
    reader = Reader(F.CountingAX(Scene().nodes))

    result = Executor(reader, AllowAll()).run(parse_line('save "/etc/nota.txt"'), document_window(), "en")

    assert result.status == FAILED and result.detail == message("en", "outside_home")
