from __future__ import annotations

import pytest

from runtime import dictated
from runtime.executor import window_script


@pytest.mark.parametrize("said, typed, code, whole", [
    ('escribí "el veloz murciélago hindú" en el documento', "veloz murciélago hindú", "es", "el veloz murciélago hindú"),
    ("escribí el veloz murciélago", "veloz murciélago", "es", "el veloz murciélago"),
    ("type the quick brown fox", "quick brown fox", "en", "the quick brown fox"),
    ("escribí hola mundo", "hola mundo", "es", "hola mundo"),
    ("escribile a la abuela hola", "hola", "es", "hola"),
    ("poné en el título Informe final", "Informe final", "es", "Informe final"),
    ("escribí el veloz murciélago", "algo que no se dijo", "es", "algo que no se dijo"),
    ("el veloz murciélago", "veloz murciélago", "es", "veloz murciélago"),
])
def test_the_article_that_opens_a_dictated_text_is_put_back_and_nothing_else_is_touched(said, typed, code, whole):
    assert dictated.whole(said, typed, code) == whole


def test_a_browser_window_is_named_by_its_place_and_loads_only_when_it_is_the_only_one():
    script = window_script("Google Chrome", "chromium", [0.0, 33.0, 1512.0, 862.0], 'Say "hi" - Google Chrome', "https://example.com/")

    assert "if (bounds of w) is {0, 33, 1512, 895}" in script
    assert 'if (count of there) is not 1 then return "no"' in script
    assert '"Say \\"hi\\" - Google Chrome" starts with its_title' in script
    assert "active tab" in script and "title of" in script


def test_safari_is_asked_for_its_current_tab_and_its_windows_name():
    script = window_script("Safari", "safari", [10.0, 40.0, 800.0, 600.0], "Wikipedia", "https://example.com/")

    assert "current tab" in script and "name of" in script and "{10, 40, 810, 640}" in script


def test_a_window_with_no_number_of_its_own_is_numbered_by_its_place_when_only_one_is_there():
    from runtime import liveapps

    def window(number, pid, x, y, w, h, layer=0):
        return {"kCGWindowNumber": number, "kCGWindowOwnerPID": pid, "kCGWindowLayer": layer,
                "kCGWindowBounds": {"X": x, "Y": y, "Width": w, "Height": h}}

    here = [window(5, 9, 0, 33, 1200, 800), window(6, 9, 100, 100, 600, 400), window(7, 4, 0, 33, 1200, 800), window(8, 9, 0, 33, 1200, 800, layer=3)]
    tied = here + [window(11, 9, 0, 33, 1200, 800)]

    assert liveapps.the_one_at((0, 33, 1200, 800), 9, here) == 5
    assert liveapps.the_one_at((0, 33, 1200, 800), 9, tied) is None
    assert liveapps.the_one_at((0, 33, 1200, 800), 9, tied, True) == 5
    assert liveapps.the_one_at((1, 1, 1, 1), 9, here) is None

    class Reader:
        class ax:
            @staticmethod
            def pid_of(window):
                return None

    assert liveapps.number_by_place(Reader(), "not a window") is None


def test_a_windows_frame_is_read_through_the_reader_not_the_platform():
    from runtime import liveapps

    class Reader:
        class ax:
            @staticmethod
            def attrs(window, names):
                assert set(names) == {"AXPosition", "AXSize"}
                return {"AXPosition": [10.0, 40.0], "AXSize": [800.0, 600.0]}

    assert liveapps.frame_of(Reader(), "win") == [10.0, 40.0, 800.0, 600.0]


def test_a_window_number_the_host_resolves_exactly_wins_over_what_the_app_reports():
    from runtime import targetwindow

    class Reader:
        class ax:
            @staticmethod
            def attr(window, name):
                return 99

            @staticmethod
            def window_id(window):
                return 31

    assert targetwindow.window_number(Reader(), "win") == 31


def test_a_window_number_the_app_reports_is_used_when_the_host_cannot_resolve_it():
    from runtime import targetwindow

    class Reader:
        class ax:
            @staticmethod
            def attr(window, name):
                return 99

            @staticmethod
            def window_id(window):
                return None

    assert targetwindow.window_number(Reader(), "win") == 99
