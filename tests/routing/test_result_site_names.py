import pytest

from runtime import live
from runtime.live import LiveCommand


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("https://www.example.com/research", "example"),
        ("https://example.com:8443/research", "example"),
        ("https://www.example.com./research", "example"),
        ("HTTPS://WWW.EXAMPLE.COM/Research", "example"),
        ("https://example.com/path/other.example.org?host=evil.example", "example"),
    ],
)
def test_site_name_uses_the_canonical_hostname_for_safe_web_results(href: str, expected: str) -> None:
    assert LiveCommand._site_name(href) == expected


def test_site_name_still_honors_configured_address_endings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(live.config(), "address_endings", ("example",))

    assert LiveCommand._site_name("https://www.alpha.example/article") == "alpha"


@pytest.mark.parametrize(
    "href",
    [
        "",
        "not a url",
        "https://[::1",
        "https://example.com:bad/path",
        "https://example.com:0/path",
        "https://example.com:70000/path",
        "https://exa mple.com/path",
        "https://example..com/path",
        "https://user:pass@example.com/path",
        "https://user@example.com/path",
        "https://@example.com/path",
        "https://example.com@other.example/path",
        "ftp://example.com/path",
        "mailto:user@example.com",
        "javascript:alert(1)",
        "//example.com/path",
    ],
)
def test_site_name_is_empty_for_unsafe_or_malformed_addresses(href: str) -> None:
    assert LiveCommand._site_name(href) == ""
