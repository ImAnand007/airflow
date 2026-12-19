import threading

import runtime.fast as fast
from runtime import site_catalog
from runtime.fast import Router


def _fake_router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None)


def _ordered_search_roots() -> list[tuple[tuple[str, ...], str, int]]:
    entries = [entry for bucket in fast.config()["search_roots"].values() for entry in bucket]
    return sorted(entries, key=lambda entry: entry[2])


def test_config_indexes_queryable_catalogue_roots_in_catalogue_order() -> None:
    cfg = fast.config()

    entries = _ordered_search_roots()
    expected = [
        (tuple(name.split()), url)
        for name, url in cfg["sites"].items()
        if fast._is_search_root(url)
    ]

    assert [(parts, url) for parts, url, _ in entries] == expected
    assert expected
    assert [rank for _, _, rank in entries] == list(range(len(entries)))
    assert all(parts[0] == first for first, bucket in cfg["search_roots"].items()
               for parts, _, _ in bucket)


def test_search_root_check_does_not_format_a_dummy_query() -> None:
    cfg = fast.config()
    original = cfg["site_search"]["youtube.com"]
    cfg["site_search"]["youtube.com"] = ("https://example.invalid/{missing}", original[1])
    try:
        is_root = fast._is_search_root("https://www.youtube.com")
    finally:
        cfg["site_search"]["youtube.com"] = original

    assert is_root is True


def test_a_search_root_is_a_searchable_site_home_page() -> None:
    assert fast._is_search_root("https://www.youtube.com") is True
    assert fast._is_search_root("https://www.youtube.com/") is True
    assert fast._is_search_root("https://www.youtube.com/results?search_query=rock") is False
    assert fast._is_search_root("https://example.com") is False
    assert fast._is_search_root(None) is False


def test_site_search_url_keeps_encoding_and_subdomain_matching() -> None:
    assert fast.site_search_url("https://www.youtube.com/watch?v=1", "rock and roll") == (
        "https://www.youtube.com/results?search_query=rock+and+roll")
    assert fast.site_search_url(
        "https://listado.mercadolibre.com.ar/licuadora", "aire acondicionado") == (
        "https://listado.mercadolibre.com.ar/aire-acondicionado")
    assert fast.site_search_url(None, "x") is None


def test_site_in_range_finds_the_longest_root_with_its_position() -> None:
    hit = Router._site_in_range(["andá", "a", "google", "maps"], 0, 4)

    assert hit == (2, 2, "https://maps.google.com")


def test_site_in_range_breaks_size_ties_by_catalogue_order() -> None:
    single_word = [entry for entry in _ordered_search_roots() if len(entry[0]) == 1]
    first, second = single_word[0], single_word[1]
    folded = [second[0][0], first[0][0]]

    hit = Router._site_in_range(folded, 0, len(folded))

    assert hit == (1, 1, first[1])


def test_leading_site_uses_the_indexed_root_with_its_joining_particle() -> None:
    router = _fake_router()
    pack = router.pack("es")

    hit = router._leading_site(pack, ["en", "youtube"], 0, 2)

    assert hit == (2, "https://www.youtube.com")


def test_resetting_the_shared_configuration_rebuilds_the_search_root_index() -> None:
    first = fast.config()["search_roots"]
    site_catalog.reset_configuration()
    second = fast.config()["search_roots"]

    assert second == first
    assert second is not first
    assert Router._site_in_range(["youtube"], 0, 1) == (0, 1, "https://www.youtube.com")


def test_concurrent_first_reads_wait_for_one_complete_configuration() -> None:
    loading = threading.Event()
    attempted = threading.Event()
    release = threading.Event()
    loaded: list[dict] = []
    results: list[dict] = []

    def fake_loader() -> dict:
        configuration = {"sites": {}, "search_roots": {}}
        loaded.append(configuration)
        loading.set()
        assert release.wait(2.0)
        return configuration

    def read() -> None:
        results.append(site_catalog.config(loader=fake_loader))

    def read_second() -> None:
        attempted.set()
        read()

    site_catalog.reset_configuration()
    first = threading.Thread(target=read)
    second = threading.Thread(target=read_second)
    try:
        first.start()
        assert loading.wait(2.0)
        second.start()
        assert attempted.wait(2.0)
        second.join(0.2)
        assert second.is_alive()
    finally:
        release.set()
        if first.ident is not None:
            first.join(2.0)
        if second.ident is not None:
            second.join(2.0)
        site_catalog.reset_configuration()

    assert not first.is_alive()
    assert not second.is_alive()
    assert len(loaded) == 1
    assert len(results) == 2
    assert results[0] is results[1] is loaded[0]


def test_parsing_user_words_does_not_change_the_catalogue_index() -> None:
    before = {first: list(bucket) for first, bucket in fast.config()["search_roots"].items()}

    _fake_router().parse("buscame unicornio magico", "es")

    assert fast.config()["search_roots"] == before
    assert "unicornio" not in fast.config()["search_roots"]
