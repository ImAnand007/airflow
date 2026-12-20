from __future__ import annotations

from runtime.realtime.resolver import Resolver
from tests.realtime.scene import screen


def test_a_role_word_finds_the_element_of_that_kind() -> None:
    found = Resolver().find("search field", screen())

    assert found is not None
    assert found.element_id == 1


def test_an_ordinal_counts_the_matching_labels() -> None:
    resolver = Resolver()

    assert resolver.find("the first result link", screen()).element_id == 2
    assert resolver.find("the last result link", screen()).element_id == 3


def test_spanish_role_words_find_the_search_field() -> None:
    found = Resolver().find("el campo de búsqueda", screen())

    assert found is not None
    assert found.element_id == 1


def test_a_description_with_no_match_is_none() -> None:
    assert Resolver().find("a purple elephant", screen()) is None


def test_a_picture_point_becomes_a_seen_element() -> None:
    snapshot = screen()
    resolver = Resolver(locate=lambda description, picture: (100.0, 200.0),
                        take_picture=lambda: b"picture")

    found = resolver.find("a nameless icon", snapshot)

    assert found is not None
    assert found.target() == "#5 12 12"
    element = snapshot.get(5)
    assert element is not None
    assert element.seen
    assert element.frame == [88.0, 188.0, 24.0, 24.0]
