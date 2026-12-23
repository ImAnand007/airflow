from __future__ import annotations

from runtime.fast import BRAIN, READY, Step
from runtime.ownlink import stay_on_page
from tests.actions.test_namedcontrol import SCREEN, _screen


def _opened(line: str, text: str) -> list[Step]:
    return [Step(0, "open", READY, line, text)]


def test_a_place_of_the_page_in_front_wins_over_a_folder_or_a_site_of_that_name() -> None:
    folder = _opened('open_path "~/Pictures"', "go to images")

    assert [step.status for step in stay_on_page(folder, "en", SCREEN)] == [BRAIN]
    assert stay_on_page(folder, "en", None) is folder


def test_an_app_and_a_link_that_leaves_the_page_never_take_that_place() -> None:
    app, site = _opened('open_app "Images"', "go to images"), _opened('open_url "https://x.example"', "open contact")
    leaving = _screen([("link", "Contact")], leaves="other.example")

    assert stay_on_page(app, "en", SCREEN) is app
    assert stay_on_page(site, "en", leaving) is site
