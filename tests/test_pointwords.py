import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from runtime import pointwords

FRAME = [0.0, 0.0, 200.0, 100.0]
POINT = (100.0, 50.0)
FONT_PATH = "/System/Library/Fonts/SFNS.ttf"


def _bitmap(image: Image.Image):
    """A real bitmap of the image, so the real crop runs: only what is read is faked. Quartz is
    imported first so its CGImage type is registered, or the crop sees a bare pointer."""
    pytest.importorskip("Quartz")
    import AppKit
    encoded = io.BytesIO()
    image.save(encoded, format="PNG")
    return AppKit.NSBitmapImageRep.alloc().initWithData_(encoded.getvalue())


def _blank(width: int, height: int):
    return _bitmap(Image.new("RGB", (width, height), (255, 255, 255)))


def _reader(boxes: list[tuple[str, list[float]]]):
    def read(image, languages=None, level=None) -> list[tuple[str, list[float]]]:
        return list(boxes)
    return read


def test_a_word_under_the_point_is_returned():
    bitmap = _blank(200, 100)

    read = _reader([("Send", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == "Send"


def test_a_word_forty_points_away_is_not_returned():
    bitmap = _blank(200, 100)

    read = _reader([("Delete", [0.7, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == ""


def test_every_text_at_the_point_is_given_so_a_short_word_beside_a_long_line_is_still_judged():
    bitmap = _blank(200, 100)

    read = _reader([("Send", [0.5, 0.5, 0.05, 0.1]), ("Thanks, see you tomorrow", [0.5, 0.5, 0.3, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == "Send | Thanks, see you tomorrow"


def test_what_is_under_a_point_tells_apart_a_screen_it_cannot_read_a_point_outside_and_an_icon_with_a_name():
    image = _blank(200, 100).CGImage()
    nothing = _reader([])
    grab = lambda pid: (image, FRAME)

    assert pointwords.under(None, 7, POINT[0], POINT[1], grab=grab, read=nothing, allowed=lambda: False).readable is False
    assert pointwords.under(None, 7, POINT[0], POINT[1], grab=lambda pid: (None, None), read=nothing, allowed=lambda: True).readable is False
    assert pointwords.under(None, 7, FRAME[0] - 30, POINT[1], grab=grab, read=nothing, allowed=lambda: True).inside is False
    named = pointwords.under(None, 7, POINT[0], POINT[1], grab=grab, read=nothing, allowed=lambda: True, name=lambda *a: "Send now")
    assert (named.readable, named.inside, named.words) == (True, True, "Send now")


def test_a_point_at_the_window_edge_clamps_the_region():
    bitmap = _blank(200, 100)

    read = _reader([("Home", [0.0, 0.5, 0.1, 0.1])])

    assert pointwords.words_at(0, 1.0, POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == "Home"


def test_a_window_already_taken_is_not_captured_again():
    bitmap = _blank(200, 100)
    captured = []

    def grab(pid: int) -> tuple:
        captured.append(pid)
        return bitmap.CGImage(), FRAME

    read = _reader([("Send", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], grab=grab, read=read) == "Send"
    assert captured == [0]

    assert pointwords.words_at(0, POINT[0], POINT[1], grab=grab, read=read, window=(bitmap.CGImage(), FRAME)) == "Send"
    assert captured == [0]


def test_nothing_is_read_when_the_window_cannot_be_captured():
    assert pointwords.words_at(0, POINT[0], POINT[1], grab=lambda pid: (None, None), read=_reader([])) == ""


def test_nothing_is_read_when_there_is_no_text():
    bitmap = _blank(200, 100)

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=_reader([])) == ""


def _rendered(word: str, size_in_points: int) -> tuple:
    """The word centered in a small window, on a light plate, at the screen's 2x scale."""
    frame = [0.0, 0.0, 400.0, 200.0]
    image = Image.new("RGB", (800, 400), (245, 245, 245))
    font = ImageFont.truetype(FONT_PATH, size_in_points * 2)
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
    draw.text((400.0 - (right - left) / 2 - left, 200.0 - (bottom - top) / 2 - top), word, font=font, fill=(20, 20, 20))
    return _bitmap(image), frame


def test_a_rendered_word_under_the_point_is_read_on_this_mac():
    pytest.importorskip("Quartz")
    bitmap, frame = _rendered("Enviar", 15)
    window = (bitmap.CGImage(), frame)

    pointwords.words_at(0, 200.0, 100.0, window=window)

    assert pointwords.words_at(0, 200.0, 100.0, window=window) == "Enviar"
