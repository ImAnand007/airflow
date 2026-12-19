from __future__ import annotations

import pytest

import runtime.fast as fast
import runtime.privacy as privacy
from runtime import preferences


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@mail.google.com:8443/mail/u/0/",
        "https://MAIL.GOOGLE.COM./mail/u/0/",
        "https://www.afip.gob.ar.:443/contribuyente_/login.xhtml",
        "https://www.galicia.ar./personas",
        "https://mail。google。com/mail",
        "https://ｍａｉｌ．ｇｏｏｇｌｅ．ｃｏｍ/mail",
    ],
)
def test_known_private_hosts_match_after_url_canonicalization(url: str) -> None:
    assert privacy.is_private(url, "com.apple.Safari") is True
    assert fast.is_private(url, "com.apple.Safari") is True


def test_a_custom_private_site_matches_messy_addresses(tmp_path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.add_private("site", "example.com", path)

    assert privacy.is_private("https://user:pass@WWW.Example.COM.:8080/a", "com.apple.Safari") is True
    assert privacy.matches("com.apple.Safari", "https://sub.example.com./") is True
    assert privacy.is_private("https://notexample.com/", "com.apple.Safari") is False
    assert privacy.is_private("https://example.com.evil.net/", "com.apple.Safari") is False


def test_a_custom_private_site_with_www_matches_its_bare_host(tmp_path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.add_private("site", "WWW.Example.com.", path)

    assert preferences.current().private_sites == ("www.example.com",)
    assert privacy.is_private("https://example.com/a", "com.apple.Safari") is True
    assert privacy.is_private("https://www.example.com/a", "com.apple.Safari") is True
    assert privacy.is_private("https://notexample.com/a", "com.apple.Safari") is False


def test_private_hosts_do_not_match_unrelated_domains(tmp_path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.add_private("site", "example.com", path)

    for url in (
        "https://afip.gob.ar.evil.example",
        "https://notgob.ar",
        "https://mybank.com",
        "https://bank.unrelated.example",
        "https://www.galicia.ar.evil.example",
        "https://notmail.google.com",
        "https://notexample.com",
        "https://example.com.evil.example",
    ):
        assert privacy.is_private(url, "com.apple.Safari") is False, url
        assert fast.is_private(url, "com.apple.Safari") is False, url


def test_unicode_confusables_do_not_match_private_hosts(tmp_path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.add_private("site", "example.com", path)

    cyrillic_galicia = "https://www.g\u0430l\u0456cia.ar/personas"
    cyrillic_example = "https://ex\u0430mple.com/"

    assert privacy.is_private(cyrillic_galicia, "com.apple.Safari") is False
    assert fast.is_private(cyrillic_galicia, "com.apple.Safari") is False
    assert privacy.is_private(cyrillic_example, "com.apple.Safari") is False


def test_unicode_hosts_match_both_their_unicode_and_punycode_spellings(tmp_path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.add_private("site", "Bücher.Example.", path)

    assert preferences.current().private_sites == ("xn--bcher-kva.example",)
    assert privacy.is_private("https://BÜCHER.example/a", "com.apple.Safari") is True
    assert privacy.is_private("https://www.xn--bcher-kva.example/a", "com.apple.Safari") is True
    assert privacy.is_private("https://www.bücher.example/a", "com.apple.Safari") is True
    assert privacy.is_private("https://bucher.example/a", "com.apple.Safari") is False


@pytest.mark.parametrize(
    "url",
    [
        "https://[::1",
        "https://example.com:not-a-port/",
        "http://",
        "https://exa mple.com/",
        "https://%zz.example/",
        "https://example.com:0/",
        "not a url",
    ],
)
def test_a_malformed_url_fails_closed_as_private(url: str) -> None:
    assert privacy.is_private(url, "com.apple.Safari") is True
    assert privacy.matches("com.apple.Safari", url) is True
    assert fast.is_private(url, "com.apple.Safari") is True


def test_an_absent_url_does_not_make_native_apps_private() -> None:
    assert privacy.is_private(None, "com.apple.Notes") is False
    assert privacy.is_private("", "com.apple.Notes") is False
    assert privacy.matches("com.apple.Notes", None) is False
    assert privacy.matches("com.apple.Notes", "") is False
    assert fast.is_private(None, "com.apple.Notes") is False
    assert fast.is_private("", "com.apple.Notes") is False
    assert privacy.is_private(None, "com.apple.mail") is True
    assert fast.is_private(None, "com.apple.mail") is True


def test_site_normalization_uses_the_same_canonical_host_form() -> None:
    assert privacy.normalize("site", "WWW.Example.com.") == "www.example.com"
    assert privacy.normalize("site", "Bücher.Example") == "xn--bcher-kva.example"
    assert privacy.normalize("site", "bu\u0308cher.example.") == "xn--bcher-kva.example"

    for invalid in (
        "example",
        "https://example.com",
        "example.com:443",
        "user@example.com",
        "example..com",
        "-example.com",
        "example.com..",
    ):
        with pytest.raises(ValueError):
            privacy.normalize("site", invalid)


def test_site_search_url_uses_canonical_hosts_and_refuses_malformed_urls() -> None:
    assert fast.site_search_url("https://user:pass@WWW.YouTube.COM.:443/watch?v=1", "rock") == (
        "https://www.youtube.com/results?search_query=rock")
    assert fast.site_search_url("https://[::1", "rock") is None
    assert fast.site_search_url("https://www.youtube.com.evil.example/", "rock") is None
    assert fast.site_search_url("https://notyoutube.com/", "rock") is None
