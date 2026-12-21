from __future__ import annotations

from runtime.result import DONE
from tests.support.savefakes import DOCUMENT, FOLDER, Files, Scene, saved

POLLS_BEFORE_THE_FILE_APPEARS = 3


class LateFiles(Files):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.asked = 0

    def written_since(self, path: str, started: float) -> bool:
        self.asked += 1
        return self.asked > POLLS_BEFORE_THE_FILE_APPEARS and super().written_since(path, started)


def test_a_file_that_appears_just_after_the_panel_closes_is_still_reported_saved():
    files = LateFiles(folders={FOLDER}, written={DOCUMENT: 2000.0})

    result = saved(Scene(), files)

    assert result.status == DONE and result.detail == DOCUMENT
