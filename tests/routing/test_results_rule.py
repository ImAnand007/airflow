"""Which link "the second result" is, on the pages where results are known by their shape."""
import time
import types

from runtime import axtree
from runtime.axtree import Element, Snapshot

from tests.commands.test_live import make

DDG = "https://duckduckgo.com/?q=OpenStreetMap&ia=web"
# What DuckDuckGo showed for "OpenStreetMap" in Chrome on 17 Dec 2026, in the order of the page:
# each result as its address and its title, the first one with links to parts of the site under
# it, and a panel beside the list with links of its own.
DDG_LINKS = [
    ("https://www.openstreetmap.org", "https://www.openstreetmap.org/"),
    ("OpenStreetMap", "https://www.openstreetmap.org/"),
    ("About OpenStreetMap provides map data for thousands of web sites, mobile apps and devices", "https://www.openstreetmap.org/about"),
    ("Communities Communities - OpenStreetMap", "https://www.openstreetmap.org/communities"),
    ("History History - OpenStreetMap", "https://www.openstreetmap.org/history"),
    ("https://openstreetmap.maps.arcgis.com › home", "https://openstreetmap.maps.arcgis.com/home/"),
    ("OpenStreetMap", "https://openstreetmap.maps.arcgis.com/home/"),
    ("https://www.openstreetmap.org › export", "https://www.openstreetmap.org/export"),
    ("Export | OpenStreetMap", "https://www.openstreetmap.org/export"),
    ("Read more on Wikipedia", "https://en.wikipedia.org/wiki/OpenStreetMap"),
    ("Instagram", "https://instagram.com/openstreetmap"),
]
WIKI = "https://es.wikipedia.org/w/index.php?search=Spinetta"
WIKI_LINKS = [
    ("Wikipedia:Desambiguación en esta página", "https://es.wikipedia.org/wiki/Wikipedia:Desambiguaci%C3%B3n"),
    ("Categoría:Wikipedia:Desambiguación", "https://es.wikipedia.org/wiki/Categor%C3%ADa:Wikipedia:Desambiguaci%C3%B3n"),
    ("Luis Alberto Spinetta, músico argentino", "https://es.wikipedia.org/wiki/Luis_Alberto_Spinetta"),
    ("Spinetta Jade, banda de rock argentina", "https://es.wikipedia.org/wiki/Spinetta_Jade"),
]


def page(links, host):
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 1}, elements=[
        Element(id=i + 1, role="AXLink", kind="link", label=label, in_web=True, href=href, region="main" if "wikipedia" in host else "",
                leaves="" if host in href.split("/")[2] else href.split("/")[2])
        for i, (label, href) in enumerate(links)])


def nth(monkeypatch, snap, url, n):
    lc, ex, _ = make({})
    monkeypatch.setattr(axtree, "capture", lambda reader, menus=False: snap)
    monkeypatch.setattr(lc, "_front_url", lambda: url, raising=False)
    step = types.SimpleNamespace(ordinal=n, text="the result", intent="open")
    rep = lc._nth_result(step, "es", time.perf_counter())
    return ex.ran, rep


def test_a_result_of_a_search_engine_is_a_page_its_address_and_title_both_lead_to(monkeypatch):
    snap = page(DDG_LINKS, "duckduckgo.com")

    assert nth(monkeypatch, snap, DDG, 1)[0] == ["press #1"]
    assert nth(monkeypatch, snap, DDG, 2)[0] == ["press #6"]      # not the first result's "About" link under it
    assert nth(monkeypatch, snap, DDG, 3)[0] == ["press #8"]


def test_a_result_of_a_wikipedia_search_is_an_article(monkeypatch):
    snap = page(WIKI_LINKS, "es.wikipedia.org")

    assert nth(monkeypatch, snap, WIKI, 1)[0] == ["press #3"]     # not the notice, not the category
    assert nth(monkeypatch, snap, WIKI, 2)[0] == ["press #4"]


OPENAI = "https://duckduckgo.com/?q=OpenAI&ia=web"
OPENAI_LINKS = [
    ("https://en.wikipedia.org › wiki › OpenAI", "https://en.wikipedia.org/wiki/OpenAI"),
    ("OpenAI - Wikipedia", "https://en.wikipedia.org/wiki/OpenAI"),
    ("https://openai.com", "https://openai.com/"),
    ("OpenAI | Research and products", "https://openai.com/"),
    ("https://www.arca.gob.ar › landing", "https://www.arca.gob.ar/landing/"),
    ("ARCA - Agencia de Recaudación", "https://www.arca.gob.ar/landing/"),
]


def named(monkeypatch, snap, url, text, lang="es"):
    from runtime.fast import Router
    lc, ex, _ = make({})
    lc.router = Router()                           # the real packs: which words name no site ("página", "site")
    monkeypatch.setattr(axtree, "capture", lambda reader, menus=False: snap)
    monkeypatch.setattr(lc, "_front_url", lambda: url, raising=False)
    step = types.SimpleNamespace(ordinal=0, text=text, intent="open")
    return ex.ran, lc._named_result(step, lang, time.perf_counter())


def test_the_site_of_a_name_is_the_result_whose_address_has_that_name(monkeypatch):
    snap = page(OPENAI_LINKS, "duckduckgo.com")

    assert named(monkeypatch, snap, OPENAI, "abrí el sitio de OpenAI")[0] == ["press #3"]       # not Wikipedia's page about it
    assert named(monkeypatch, snap, OPENAI, "open the Open AI website", "en")[0] == ["press #3"]
    assert named(monkeypatch, snap, OPENAI, "abrí la página de ARCA")[0] == ["press #5"]        # arca.gob.ar is called arca


def test_a_name_no_result_has_is_left_to_whoever_can_read_the_page(monkeypatch):
    snap = page(OPENAI_LINKS, "duckduckgo.com")

    assert named(monkeypatch, snap, OPENAI, "abrí el sitio de Anthropic") == ([], None)
    assert named(monkeypatch, snap, OPENAI, "abrí la página") == ([], None)                      # "página" names no site


def test_the_named_result_is_found_on_a_fresh_read_not_on_one_kept_from_before(monkeypatch):
    from runtime.fast import Router
    from tests.commands.test_live import kept_before_scrolling
    lc, ex, session = make({})
    lc.router = Router()
    kept_before_scrolling(session, page(OPENAI_LINKS[2:], "duckduckgo.com"))        # the OpenAI result was #1 then
    monkeypatch.setattr(axtree, "capture", lambda reader, menus=False: page(OPENAI_LINKS, "duckduckgo.com"))
    monkeypatch.setattr(lc, "_front_url", lambda: OPENAI, raising=False)
    step = types.SimpleNamespace(ordinal=0, text="open the OpenAI website", intent="open")

    lc._named_result(step, "en", time.perf_counter())

    assert ex.ran == ["press #3"]


def test_a_no_to_the_named_result_ends_the_command(monkeypatch):
    from runtime.executor import REFUSED
    from runtime.fast import Router
    lc, ex, _ = make({}, statuses={"press #3": REFUSED})
    lc.router = Router()
    snap = page(OPENAI_LINKS, "duckduckgo.com")
    monkeypatch.setattr(axtree, "capture", lambda reader, menus=False: snap)
    monkeypatch.setattr(lc, "_front_url", lambda: OPENAI, raising=False)
    step = types.SimpleNamespace(ordinal=0, text="open the OpenAI website", intent="open")

    rep = lc._named_result(step, "en", time.perf_counter())

    assert ex.ran == ["press #3"] and rep.refused and lc.refused and lc.halted == "the user said no"


def test_only_a_page_of_search_results_is_read_this_way(monkeypatch):
    snap = page(OPENAI_LINKS, "es.wikipedia.org")

    assert named(monkeypatch, snap, WIKI, "abrí el sitio de OpenAI") == ([], None)
