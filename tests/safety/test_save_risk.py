from __future__ import annotations

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.safety import classify

APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}


def screen() -> Snapshot:
    return Snapshot(app=dict(APP), elements=[Element(1, "AXTextArea", "textarea", "nota", value="hola")])


def test_saving_a_new_file_in_the_home_folder_is_the_users_own_request():
    assert classify(parse_line('save "~/Documents/nota.txt"'), screen()) is None


def test_a_save_with_no_screen_to_read_is_still_the_users_own_request():
    assert classify(parse_line('save "~/Documents/nota.txt"'), None) is None
