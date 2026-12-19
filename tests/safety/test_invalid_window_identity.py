from dataclasses import dataclass

import pytest

from runtime.binding import Binding
from vendor.opendive.mac.tree import MAX_TEXT


@dataclass
class Screen:
    window: str | None = "first"
    page: str | None = "tab1"
    url: object = "https://example.org/"

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return self.window
        if name == "AXChildren":
            return [self.page]
        if name == "AXURL":
            return self.url
        return None

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)


def page_node(url: object = "https://example.org/") -> dict[str, object]:
    return {"role": "AXWebArea", "_ax": "tab1", "url": url}


def test_a_missing_window_identity_on_both_sides_does_not_match() -> None:
    captured = Binding(None, (0,), "tab1", "https://example.org/")

    assert not captured.matches(Screen(window=None), 3)


@pytest.mark.parametrize("url", [True, False, 1, 0])
def test_a_captured_non_string_url_never_proves_identity(url: object) -> None:
    captured = Binding.capture({"_ax": "first", "children": [page_node(url)]})

    assert captured is not None
    assert captured.window == "first"
    assert captured.page == "tab1"
    assert captured != Binding("first", (0,), "tab1", "")
    assert not captured.matches(Screen(url="https://example.org/"), 3)
    assert not captured.matches(Screen(url=""), 3)
    assert not captured.matches(Screen(url=None), 3)


@pytest.mark.parametrize("url", [True, False, 1, 0])
def test_a_live_non_string_url_is_not_treated_as_a_missing_page(url: object) -> None:
    captured = Binding("first", (0,), "tab1", "")

    assert not captured.matches(Screen(url=url), 3)


@pytest.mark.parametrize("node", [page_node(""), {"role": "AXWebArea", "_ax": "tab1"}])
def test_missing_or_blank_string_urls_still_match_their_empty_page(node: dict[str, object]) -> None:
    captured = Binding.capture({"_ax": "first", "children": [node]})

    assert captured is not None
    assert captured.url == ""
    assert captured.matches(Screen(url=""), 3)
    assert captured.matches(Screen(url=None), 3)
    assert not captured.matches(Screen(url="https://example.org/"), 3)


def test_a_valid_url_matches_the_exact_address_only() -> None:
    captured = Binding.capture({"_ax": "first", "children": [page_node()]})

    assert captured is not None
    assert captured.matches(Screen(url="https://example.org/"), 3)
    assert not captured.matches(Screen(url="https://example.org/elsewhere"), 3)


def test_the_maximum_url_length_still_matches_exactly() -> None:
    url = "https://example.org/".ljust(MAX_TEXT, "a")
    captured = Binding.capture({"_ax": "first", "children": [page_node(url)]})

    assert captured is not None
    assert captured.matches(Screen(url=url), 3)
    assert not captured.matches(Screen(url=url + "other"), 3)
