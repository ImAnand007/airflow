"""The spoken-site catalogue: `data/sites.yaml`, checked for the shape the runtime needs.

The catalogue is data, not code, so this module is its schema. It loads the file and
asserts the invariants the fast path will rely on when it turns a spoken site name into an
`open_url` line: unique ids, https home pages, names in both languages, no name claimed by
two sites, and search templates that carry exactly one `{q}` and a known encoding style.

It reads the file directly, without importing the runtime, so a broken catalogue fails here
before any of it reaches the router.
"""
from __future__ import annotations

import os

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PATH = os.path.join(ROOT, "data", "sites.yaml")
LANGS = ("es", "en")
STYLES = {"plus", "dashes", "percent"}


@pytest.fixture(scope="module")
def sites() -> list[dict]:
    with open(PATH, encoding="utf-8") as f:
        loaded = yaml.safe_load(f)
    assert isinstance(loaded, list) and loaded, "data/sites.yaml must be a non-empty list"
    return loaded


def test_the_catalogue_is_big_enough(sites):
    assert len(sites) >= 120


def test_ids_are_unique(sites):
    ids = [s["id"] for s in sites]
    assert len(set(ids)) == len(ids)


def test_every_home_page_is_https(sites):
    for s in sites:
        assert str(s["url"]).startswith("https://"), s["id"]


def test_every_site_has_names_in_both_languages(sites):
    for s in sites:
        names = s.get("names") or {}
        for code in LANGS:
            assert names.get(code), f"{s['id']} has no {code} names"


def test_no_name_belongs_to_two_sites(sites):
    owner: dict[str, str] = {}
    for s in sites:
        for code in LANGS:
            for name in (s.get("names") or {}).get(code, []):
                assert owner.setdefault(name, s["id"]) == s["id"], name


def test_names_are_lowercase(sites):
    for s in sites:
        for code in LANGS:
            for name in (s.get("names") or {}).get(code, []):
                assert name == name.lower(), (s["id"], name)


def test_every_search_template_has_exactly_one_query_slot(sites):
    for s in sites:
        if "search" in s:
            assert str(s["search"]).count("{q}") == 1, s["id"]


def test_search_templates_stay_on_https(sites):
    for s in sites:
        if "search" in s:
            assert str(s["search"]).startswith("https://"), s["id"]


def test_search_style_is_one_of_the_three(sites):
    for s in sites:
        if "search_style" in s:
            assert s["search_style"] in STYLES, s["id"]


def test_a_search_declares_its_style(sites):
    for s in sites:
        if "search" in s:
            assert s.get("search_style") in STYLES, s["id"]
