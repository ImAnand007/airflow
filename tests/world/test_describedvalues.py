from __future__ import annotations

import pytest

from runtime.world.match import known
from runtime.world.shipped import FOLDER, in_folder

FILES, EDITOR = "com.apple.finder", "com.apple.TextEdit"


def solved(request_text: str, language: str, bundle: str) -> list[str] | None:
    """The lines the skills that ship run for a request with an app in front."""
    lines = known(in_folder(FOLDER, "es"), request_text, language, bundle)

    return None if lines is None else [line.line() for line in lines]


@pytest.mark.parametrize(("language", "bundle", "request_text"), [
    ("en", FILES, "create a folder named after Lima"),
    ("en", FILES, "rename the folder Photos to uppercase"),
    ("en", EDITOR, "replace everything with hello in the whole document"),
    ("en", EDITOR, "replace hello with nothing in the whole document"),
    ("en", EDITOR, "put the word after Lima in bold"),
    ("es", FILES, "creá una carpeta llamada así"),
    ("es", FILES, "renombrá la carpeta Fotos a mayúsculas"),
    ("es", EDITOR, "reemplazá todo por hola en todo el documento"),
])
def test_a_request_that_only_says_what_its_value_is_goes_to_the_planner(
        language: str, bundle: str, request_text: str) -> None:
    assert solved(request_text, language, bundle) is None


@pytest.mark.parametrize(("language", "bundle", "request_text", "line"), [
    ("en", FILES, "create a folder named taxes", 'run "create folder in finder" "taxes"'),
    ("en", FILES, "create a folder named After Lima", 'run "create folder in finder" "After Lima"'),
    ("en", FILES, 'create a folder named "after Lima"', 'run "create folder in finder" "after Lima"'),
    ("en", FILES, "rename the folder Photos to Tax Reports", 'run "rename in finder" "Photos" "Tax Reports"'),
    ("en", EDITOR, "put the word all in bold", 'run "bold words in textedit" "all"'),
    ("es", FILES, "creá una carpeta llamada «así»", 'run "create folder in finder" "así"'),
    ("es", EDITOR, "subrayá la palabra todo", 'run "underline words in textedit" "todo"'),
    ("es", EDITOR, "reemplazá chau por hola en todo el documento", 'run "replace all in textedit" "chau" "hola"'),
])
def test_a_value_that_is_a_name_still_needs_no_planner(
        language: str, bundle: str, request_text: str, line: str) -> None:
    assert solved(request_text, language, bundle) == [line]
