from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.describe import description, line_description


@pytest.mark.parametrize("url", [
    "https://[::1",
    "https://example.com:0/x",
    "https://example.com:99999/x",
    "https://example.com:abc/x",
    "https://not a url/x",
])
@pytest.mark.parametrize("lang", ["en", "es"])
def test_an_open_url_with_a_malformed_address_has_no_description(url: str, lang: str) -> None:
    assert line_description(f'open_url "{url}"', lang) is None


def test_an_open_url_with_a_valid_port_and_userinfo_shows_only_the_host() -> None:
    action = parse_line('open_url "https://user:secret@www.example.com:8443/private"')
    shown = description(action, "en")

    assert shown is not None
    assert shown == "Opening example.com"
    assert "user" not in shown
    assert "secret" not in shown


def test_an_open_url_with_a_bare_domain_still_shows_the_host() -> None:
    assert line_description('open_url "wikipedia.org"', "en") == "Opening wikipedia.org"
    assert line_description('open_url "www.wikipedia.org/x"', "es") == "Abriendo wikipedia.org"
