from __future__ import annotations

from runtime.axtree import _host, _leaves


def test_a_host_only_address_with_a_fragment_keeps_only_its_site() -> None:
    assert _host("https://example.com#section") == "example.com"
    assert _host("http://example.com#section") == "example.com"


def test_a_fragment_cannot_pass_userinfo_off_as_the_site() -> None:
    assert _host("https://user@example.com#section") == "example.com"


def test_a_fragment_cannot_pass_a_port_off_as_the_site() -> None:
    assert _host("https://example.com:8080#section") == "example.com"


def test_a_fragment_after_a_query_still_keeps_only_the_site() -> None:
    assert _host("https://example.com?q=1#section") == "example.com"


def test_a_fragment_payload_with_an_at_sign_cannot_become_the_site() -> None:
    assert _host("https://example.com#@evil.example") == "example.com"


def test_a_fragment_payload_that_looks_like_a_port_cannot_become_the_site() -> None:
    assert _host("https://example.com#:9999") == "example.com"


def test_a_fragment_does_not_stop_www_from_being_dropped() -> None:
    assert _host("https://www.example.com#section") == "example.com"


def test_a_fragment_of_another_site_does_not_hide_that_a_link_leaves() -> None:
    assert _leaves("https://other.example#@mine.example", "mine.example") == "other.example"


def test_a_fragment_does_not_make_a_same_site_link_look_like_it_leaves() -> None:
    assert _leaves("https://mine.example/page#section", "mine.example") == ""


def test_addresses_without_a_fragment_are_unchanged() -> None:
    assert _host("https://example.com/page?q=1") == "example.com"
    assert _host("https://user@example.com:8080/page") == "example.com"
    assert _leaves("https://example.com/page", "example.com") == ""


def test_an_address_that_is_not_web_has_no_site() -> None:
    assert _host(None) == "" and _host("/page") == "" and _host("javascript:alert(1)") == ""
    assert _host("https://#section") == ""
