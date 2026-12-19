from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

import runtime.fast as fast
import runtime.privacy as privacy
from runtime import hosts, preferences


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def test_canonical_host_normalizes_case_dots_and_unicode() -> None:
    assert hosts.canonical_host("  WWW.Example.COM. ") == "www.example.com"
    assert hosts.canonical_host("bu\u0308cher.example.") == "xn--bcher-kva.example"
    assert hosts.canonical_host("BÜCHER.example") == "xn--bcher-kva.example"


@pytest.mark.parametrize("host", ["", ".", "example..com", "-example.com", "example.com..", "a" * 64 + ".com"])
def test_canonical_host_rejects_empty_and_invalid_hosts(host: str) -> None:
    with pytest.raises(ValueError):
        hosts.canonical_host(host)


def test_canonical_url_host_preserves_userinfo_and_port_boundaries() -> None:
    assert hosts.canonical_url_host("https://user:pass@WWW.Example.COM.:443/a") == "www.example.com"
    assert hosts.canonical_url_host("//MAIL.GOOGLE.COM./mail") == "mail.google.com"
    assert hosts.canonical_url_host("example.com") == "example.com"


@pytest.mark.parametrize("url", ["https://[::1", "https://example.com:0/", "https://%zz.example/", "not a url"])
def test_canonical_url_host_rejects_malformed_addresses(url: str) -> None:
    with pytest.raises(ValueError):
        hosts.canonical_url_host(url)


def test_match_key_strips_only_a_default_www_prefix() -> None:
    assert hosts.match_key("WWW.Example.COM.") == "example.com"
    assert hosts.match_key("wwwx.example.com") == "wwwx.example.com"
    assert hosts.match_key("sub.www.example.com") == "sub.www.example.com"


def test_domain_index_preserves_configuration_order_and_subdomain_boundaries() -> None:
    index = hosts.DomainIndex(["example.com", "shop.example.com", "not a domain"])
    reverse = hosts.DomainIndex(["shop.example.com", "example.com"])

    assert index.find("WWW.Shop.Example.COM.") == "example.com"
    assert reverse.find("www.shop.example.com") == "shop.example.com"
    assert index.contains("mail.example.com") is True
    assert index.find("notexample.com") is None
    assert index.find("example.com.evil.net") is None


def test_domain_index_matches_unicode_domains_by_their_canonical_form() -> None:
    index = hosts.DomainIndex(["Bücher.Example"])

    assert index.find("www.xn--bcher-kva.example") == "Bücher.Example"
    assert index.contains("sub.bücher.example") is True
    assert index.contains("bucher.example") is False


def test_matches_host_skips_invalid_domains_and_keeps_subdomain_boundaries() -> None:
    assert hosts.matches_host("WWW.Example.COM.", ["not a domain", "example.com"]) is True
    assert hosts.matches_host("notexample.com", ["example.com"]) is False
    assert hosts.matches_host("example.com.evil.net", ["example.com"]) is False


def test_malformed_urls_fail_closed_as_private() -> None:
    assert hosts.is_private_url("https://[::1", ()) is True
    assert privacy.is_private("https://[::1", "com.apple.Safari") is True
    assert fast.is_private("https://[::1", "com.apple.Safari") is True


def test_site_search_url_uses_canonical_userinfo_and_trailing_dot_hosts() -> None:
    assert fast.site_search_url("https://user:pass@WWW.YouTube.COM.:443/watch?v=1", "rock") == (
        "https://www.youtube.com/results?search_query=rock")
    assert fast.site_search_url("https://www.youtube.com.evil.example/", "rock") is None
    assert fast.site_search_url("https://[::1", "rock") is None


def test_a_custom_private_site_hides_searches_and_classifies_the_page(tmp_path: Path) -> None:
    settings_path = str(tmp_path / "settings.json")
    preferences.add_private("site", "youtube.com", settings_path)

    assert privacy.is_private("https://www.youtube.com/watch?v=1", None) is True
    assert privacy.matches(None, "https://www.youtube.com/watch?v=1") is True
    assert fast.site_search_url("https://www.youtube.com/watch?v=1", "rock") is None
