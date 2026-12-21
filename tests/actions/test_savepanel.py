from __future__ import annotations

from types import SimpleNamespace

import tests.support.axfakes as F
from runtime import host, savedialog
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.result import DONE, FAILED, STOPPED
from runtime.safety import AllowAll
from runtime.savepanel import message, panel_failure
from tests.support.savefakes import DOCUMENT, FOLDER, ORIGINAL, Files, Reader, Scene, saved

NEW_DOCUMENT_KEYS = ["cmd+s", "cmd+shift+g", "enter", "cmd+a", "enter"]


def test_a_new_document_is_saved_through_the_panel_to_the_given_path():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.typed == [FOLDER, "nota.txt"]
    assert scene.pressed == NEW_DOCUMENT_KEYS


def test_the_same_app_saves_a_new_document_twice_in_a_row():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    first = saved(scene, files)
    second = saved(scene, files)

    assert first.status == DONE and second.status == DONE
    assert scene.pressed == NEW_DOCUMENT_KEYS * 2


def test_a_document_that_already_has_a_file_is_saved_as_from_the_menu_entry():
    scene = Scene(document=ORIGINAL)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.element_pressed == ["save as item"]
    assert scene.in_place == []
    assert "cmd+shift+s" not in scene.pressed and "cmd+s" not in scene.pressed


def test_a_document_that_already_holds_the_requested_file_is_saved_in_place():
    scene = Scene(document=DOCUMENT)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.in_place == [DOCUMENT]
    assert scene.pressed == ["cmd+s"]
    assert scene.element_pressed == [] and scene.typed == []


def test_a_document_whose_file_the_app_extends_is_saved_in_place():
    scene = Scene(document=DOCUMENT + ".rtf")
    files = Files(folders={FOLDER}, written={DOCUMENT + ".rtf": 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT + ".rtf"
    assert scene.in_place == [DOCUMENT + ".rtf"]


def test_a_document_whose_file_is_not_the_requested_path_is_saved_as():
    scene = Scene(document=ORIGINAL)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.in_place == [] and scene.element_pressed == ["save as item"]


def test_a_save_as_hidden_behind_the_option_key_is_sent_as_its_shortcut():
    scene = Scene(document=ORIGINAL, save_as="alternate")
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.pressed[0] == "cmd+shift+alt+s"
    assert "cmd+shift+s" not in scene.pressed
    assert scene.element_pressed == []


def test_an_app_without_the_option_variant_uses_its_save_as_entry():
    scene = Scene(document=ORIGINAL, save_as="plain")
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.element_pressed == ["save as item"]


def test_an_extension_the_app_appends_to_the_name_is_accepted_and_reported():
    scene = Scene(extension=".rtf")
    written = DOCUMENT + ".rtf"
    files = Files(folders={FOLDER}, written={written: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == written
    assert scene.typed[-1] == "nota.txt"


def test_the_name_field_is_emptied_before_the_file_name_is_typed():
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    saved(scene, files)

    assert scene.pressed[:3] == ["cmd+s", "cmd+shift+g", "enter"]
    assert "cmd+a" in scene.pressed


def test_a_panel_that_never_appears_fails_with_what_blocked():
    scene = Scene(panel=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "no_panel")
    assert scene.typed == []


def test_a_panel_without_a_name_field_fails_with_what_blocked():
    scene = Scene(name_field=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "no_name_field", True)
    assert scene.typed == []
    assert scene.panel_open is False


def test_an_existing_file_at_the_named_path_is_replaced():
    scene = Scene(replace=True)
    files = Files(folders={FOLDER}, files={DOCUMENT}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == f"replaced {DOCUMENT}"
    assert scene.pressed[-1] == "enter"


def test_a_replace_prompt_for_a_path_that_does_not_exist_is_cancelled():
    scene = Scene(replace=True)
    files = Files(folders={FOLDER})

    result = saved(scene, files)

    assert result.status == FAILED and result.detail == panel_failure("en", "panel_stuck", True)
    assert "replace cancel" in scene.element_pressed and scene.replace_open is False


def test_a_panel_already_open_is_used_instead_of_pressing_a_save_command():
    scene = Scene(open_panel=True)
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(scene, files)

    assert result.status == DONE and result.detail == DOCUMENT
    assert "cmd+s" not in scene.pressed and "cmd+shift+s" not in scene.pressed


def test_a_document_with_a_file_and_no_save_as_entry_fails_saying_so():
    scene = Scene(document=ORIGINAL, save_as="none")

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "no_save_as")
    assert scene.pressed == [] and scene.element_pressed == []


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

    assert result.status == FAILED and result.detail == panel_failure("en", "not_written", True)
    assert "nota.txt" in scene.typed


def test_a_panel_that_does_not_close_is_cancelled_and_fails():
    scene = Scene(closes=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "panel_stuck", True)
    assert scene.pressed[-1] == "enter" and any("cancel" in handle for handle in scene.element_pressed)
    assert scene.panel_open is False


def test_a_panel_this_action_opened_without_a_cancel_button_is_closed_with_escape():
    scene = Scene(closes=False, cancel_button=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == panel_failure("en", "panel_stuck", True)
    assert scene.pressed[-1] == "escape" and scene.panel_open is False


def test_a_stuck_panel_this_action_did_not_open_is_left_alone():
    scene = Scene(open_panel=True, closes=False)

    result = saved(scene, Files(folders={FOLDER}))

    assert result.status == FAILED and result.detail == message("en", "panel_stuck")
    assert scene.element_pressed == []


def test_no_document_in_front_fails_before_the_panel_is_asked_for():
    scene = Scene(window=False)

    result = scene.panel(Files(folders={FOLDER})).save(parse_line('save "~/Documents/nota.txt"'))

    assert result.status == FAILED and result.detail == message("en", "no_document")
    assert scene.pressed == []


def test_a_stopped_action_reports_stopped():
    scene = Scene(panel=False)

    result = scene.panel(Files(folders={FOLDER}), stop=lambda: True).save(parse_line('save "~/Documents/nota.txt"'))

    assert result.status == STOPPED


def test_the_executor_dispatches_a_save_line_to_the_panel():
    reader = Reader(F.CountingAX(Scene().nodes))

    result = Executor(reader, AllowAll()).run(parse_line('save "/etc/nota.txt"'), None, "en")

    assert result.status == FAILED and result.detail == message("en", "outside_home")


def a_host_naming(field: str, identifier: str) -> SimpleNamespace:
    """A host that names one panel field the way a platform does."""
    return SimpleNamespace(screen=SimpleNamespace(panel_field_identifier=lambda name: identifier if name == field else ""))


def test_the_panel_field_identifier_is_asked_of_the_host() -> None:
    host.set_host(a_host_naming(savedialog.NAME_FIELD, "the-name-field"))
    try:
        assert savedialog.panel_field_identifier(savedialog.NAME_FIELD) == "the-name-field"
    finally:
        host.set_host(None)


def test_a_platform_that_cannot_name_a_panel_field_has_none() -> None:
    host.set_host(SimpleNamespace())
    try:
        assert savedialog.panel_field_identifier(savedialog.GO_TO_FOLDER_FIELD) == ""
    finally:
        host.set_host(None)


def test_the_folder_sheet_is_found_by_its_role_when_the_platform_names_no_field() -> None:
    """The engine keeps the field it finds for itself when the system names none."""
    scene = Scene()
    files = Files(folders={FOLDER}, written={DOCUMENT: 2000.0})
    host.set_host(a_host_naming(savedialog.NAME_FIELD, "the-name-field"))

    try:
        result = saved(scene, files)
    finally:
        host.set_host(None)

    assert result.status == DONE and result.detail == DOCUMENT
    assert scene.typed == [FOLDER, "nota.txt"]
