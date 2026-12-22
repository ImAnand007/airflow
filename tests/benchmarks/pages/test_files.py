import re

import pytest

from benchmark.pages.catalog import FOLDER, page_names

KIT_PATTERN = re.compile(r"/\* kit \*/\n(.*?)/\* end kit \*/", re.DOTALL)
SHAPE_NAMESPACE = "http://www.w3.org/2000/svg"
OUTSIDE_PATTERN = re.compile(r"https?://|@import|\burl\(|\bsrc=|\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon")
UNSEEDED_PATTERN = re.compile(r"Math\.random|Date\.now|new Date\(\)")
LONG_DASH = chr(0x2014)


def _text_of(page: str) -> str:
    return (FOLDER / f"{page}.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("page", page_names())
def test_every_page_carries_the_same_kit(page: str) -> None:
    style, script = KIT_PATTERN.findall(_text_of(page))

    assert [style, script] == KIT_PATTERN.findall(_text_of(page_names()[0]))


@pytest.mark.parametrize("page", page_names())
def test_a_page_loads_nothing_from_outside(page: str) -> None:
    text = _text_of(page).replace(SHAPE_NAMESPACE, "")

    assert not OUTSIDE_PATTERN.search(text)


@pytest.mark.parametrize("page", page_names())
def test_a_page_depends_only_on_its_address(page: str) -> None:
    assert not UNSEEDED_PATTERN.search(_text_of(page))


@pytest.mark.parametrize("page", page_names())
def test_a_page_has_no_long_dash(page: str) -> None:
    text = _text_of(page)

    assert LONG_DASH not in text and "\\u2014" not in text
