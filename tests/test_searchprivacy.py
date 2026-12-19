from runtime.fast import BRAIN, READY, Router, site_search_url


def router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def steps(text: str, code: str = "en", site: str | None = None) -> list[tuple[str, str | None]]:
    parsed = router().parse(text, code, final=True, site=site)
    return [(step.status, step.line) for step in parsed]


def test_site_search_url_refuses_a_private_subdomain_of_a_public_search_site() -> None:
    assert site_search_url("https://mail.google.com/mail/u/0/", "secret") is None


def test_site_search_url_keeps_matching_a_public_subdomain() -> None:
    assert site_search_url("https://www.youtube.com/watch?v=1", "rock") == (
        "https://www.youtube.com/results?search_query=rock")


def test_search_from_a_private_site_in_front_fails_closed() -> None:
    assert steps("search for bank statements", site="https://mail.google.com/mail/u/0/") == [(BRAIN, None)]


def test_search_naming_a_private_site_fails_closed() -> None:
    assert steps("search for bank statements on Gmail") == [(BRAIN, None)]


def test_search_naming_a_private_site_in_spanish_fails_closed() -> None:
    assert steps("buscá extractos bancarios en Gmail", "es") == [(BRAIN, None)]


def test_search_naming_a_private_site_at_the_start_fails_closed() -> None:
    assert steps("search on Gmail for bank statements") == [(BRAIN, None)]
    assert steps("buscá en Gmail extractos bancarios", "es") == [(BRAIN, None)]


def test_search_naming_a_private_bank_site_fails_closed() -> None:
    assert steps("search for my balance on Galicia") == [(BRAIN, None)]
    assert steps("buscá mi saldo en Galicia", "es") == [(BRAIN, None)]


def test_play_naming_a_private_site_does_not_fall_back_to_public_playback() -> None:
    assert steps("play bank statements on Gmail") == [(BRAIN, None)]
    assert steps("poné un video sobre extractos bancarios en Gmail", "es") == [(BRAIN, None)]


def test_search_naming_a_public_site_still_searches_there() -> None:
    assert steps("search for Spinetta on YouTube") == [
        (READY, 'open_url "https://www.youtube.com/results?search_query=Spinetta"')]


def test_standalone_search_without_private_context_still_uses_web_search() -> None:
    assert steps("search for flights to Bariloche") == [
        (READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"')]


def test_search_from_a_site_the_user_marked_private_fails_closed(tmp_path, monkeypatch) -> None:
    import runtime.preferences as preferences

    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "settings.json"))
    preferences.load()
    try:
        preferences.add_private("site", "example.com")
        assert steps("search for flights", site="https://www.example.com/a") == [(BRAIN, None)]
    finally:
        preferences.reset()
