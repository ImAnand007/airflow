from __future__ import annotations

RENAME, MOVE, COPY = "rename", "move_file", "copy_file"
MAKE_FOLDER, TRASH, LIST = "make_folder", "trash", "list_folder"
# How many quoted texts the line of each verb has.
TEXTS = {RENAME: 2, MOVE: 2, COPY: 2, MAKE_FOLDER: 1, TRASH: 1, LIST: 1}
VERBS = frozenset(TEXTS)
CHANGING_VERBS = VERBS - {LIST}

NOW = "it is {now} now"
UNDO = "; to undo: {lines}"
UNDONE = "the last work on files was undone"
IN_THE_TRASH = "it is in the trash now"
MADE = "the folder {now} is there now"
ALREADY_A_FOLDER = "the folder {now} was already there"
KEPT_EXTENSION = "; its extension was kept"
SAME_NAME = "it already has that name"
ALREADY_THERE = "it is already in that folder"

MISSING = "there is nothing at {path}: list its folder for the real name"
IN_THE_WAY = ("{path} is already there, and nothing was changed. If it has to be replaced, put that one in the trash "
              "first; else use another name")
ITSELF = ("{path} is the very one to copy, and nothing was changed: leave it there. For a second file beside it, give "
          "the whole path of the new one with another name")
FOLDER_ITSELF = ("{path} is the very one to copy, and nothing was changed: leave it there. For a second folder beside it, "
                 "copy it into another folder, rename that copy and move it back")
NO_FOLDER = "there is no folder {path}: make it first"
NOT_A_FOLDER = "{path} is not a folder"
NOT_A_NAME = "the new name is only a name, with no folder in it"
INTO_ITSELF = "a folder does not go into itself"
NOT_DONE = "it was sent, but the disk does not show it: list the folder before going on"
NOT_ALLOWED = ("macOS did not let Airflow do that: the file or folder is locked or protected, or the person has to allow "
               "Airflow in System Settings, Privacy & Security, Files and Folders")
TRASH_IS_CLOSED = ("macOS did not let Airflow take it out of the Trash: the person takes it out by hand, or allows Airflow in "
                   "System Settings, Privacy & Security, Full Disk Access")
FAILED = "the system refused: {why}"
CUT_SHORT = "; {path} is there now and is not whole: put it in the trash before anything else is done with it"
