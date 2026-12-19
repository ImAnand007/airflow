from __future__ import annotations

import re
import urllib.parse

from .site_catalog import (
    _domain_match,
    _is_search_root,
    _url_host,
    config,
)

_DOMAIN = re.compile(r"(?<![\w@.])((?:[a-z0-9-]+\.)+[a-z]{2,})(?![\w.]*@)\b", re.I)
_TLDS = {
    "com", "org", "net", "ar", "io", "dev", "app", "edu", "gob", "gov", "es", "co", "ai", "tv",
    "me", "info", "uk", "mx", "br", "cl", "uy", "us", "de", "fr", "it",
}


def _encoded(query: str, style: str) -> str:
    """A query the way a site's address carries it (data/sites.yaml: search_style)."""
    if style == "dashes":
        return urllib.parse.quote(query.replace(" ", "-"))
    if style == "percent":
        return urllib.parse.quote(query)
    return urllib.parse.quote_plus(query)


def _is_private_search_url(url: str | None) -> bool:
    """Whether this address is one whose searches must stay off the web."""
    if not url:
        return False
    from . import privacy
    return privacy.is_private(url, None)


def _is_private_search_host(host: str) -> bool:
    from . import privacy

    return privacy.is_private_site_host(host)


def site_search_url(url: str | None, query: str) -> str | None:
    """The search-results URL of the site that `url` belongs to, when we know how it searches."""
    host = _url_host(url)
    if not host or _is_private_search_host(host):
        return None

    domain = _domain_match(host, "site_search")
    if domain is None:
        return None

    template, style = config()["site_search"][domain]
    return template.format(q=_encoded(query, style))


def _site_address(url: str | None, what: str) -> tuple[str, str] | None:
    """(address with {q}, encoding style) of one of a site's addresses (data/sites.yaml), or None."""
    if not url:
        return None

    host = _url_host(url)
    if not host:
        return None

    table_name = "site_" + what
    domain = _domain_match(host, table_name)
    if domain is None:
        return None

    table = config().get(table_name) or {}
    return table[domain]


def site_people_url(url: str | None, query: str) -> str | None:
    """The address of a site's search for people, accounts or channels (data/sites.yaml: people),
    or None where the site has none."""
    found = _site_address(url, "people")
    return found[0].format(q=_encoded(query, found[1])) if found and query else None


def site_handle_url(url: str | None, handle: str) -> str | None:
    """The address of an account by its handle (data/sites.yaml: handle), or None."""
    found = _site_address(url, "handle")
    return found[0].format(q=_encoded(handle, found[1])) if found and handle else None


# The controls that share their key with another: a switch has one key and two states.
PLAYER_SAME_KEY = {"pause": "play", "resume": "play", "unmute": "mute", "windowed": "fullscreen"}


def player_key(url: str | None, control: str) -> str:
    """The page's own key for a player control on the site `url` belongs to (data/sites.yaml:
    player_keys), or "" when the site or the control is not known."""
    control = PLAYER_SAME_KEY.get(control, control)
    if not url or not control:
        return ""

    host = _url_host(url)
    if not host:
        return ""

    domain = _domain_match(host, "site_player_keys")
    if domain is None:
        return ""

    keys = (config().get("site_player_keys") or {}).get(domain) or {}
    return str(keys.get(control) or "")


def site_fact(url: str | None, what: str) -> str:
    """One thing data/sites.yaml knows about the site an address belongs to ("result_path": what
    a result's address looks like there), or ""."""
    if not url:
        return ""

    host = _url_host(url)
    if not host:
        return ""

    table_name = "site_" + what
    domain = _domain_match(host, table_name)
    if domain is None:
        return ""

    table = config().get(table_name) or {}
    return table.get(domain, "")


def site_sort_url(url: str | None, how: str) -> str | None:
    """The same page of results, in another order ("low": cheapest first, "high": dearest first),
    for the sites whose way of ordering is known (data/sites.yaml: sort). None for any other page:
    there the order is chosen on the screen, by whoever can see it."""
    if not url:
        return None

    host = _url_host(url)
    if not host:
        return None

    domain = _domain_match(host, "site_sort")
    if domain is None:
        return None

    ways = (config().get("site_sort") or {}).get(domain)
    way = ways.get(how) if isinstance(ways, dict) else None
    if not isinstance(way, dict):
        return None

    parts = urllib.parse.urlparse(url)
    if way.get("append"):                      # the order is the end of the path (Mercado Libre)
        path = re.sub(r"_OrderId_[^/?#]*", "", parts.path).rstrip("/")
        if not path:
            return None
        return urllib.parse.urlunparse(parts._replace(path=path + str(way["append"]), query="", fragment=""))
    if way.get("param"):                       # the order is a parameter of the search
        key, _, value = str(way["param"]).partition("=")
        query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != key]
        if not query:
            return None                        # not a page of results
        ordered_query = urllib.parse.urlencode(query + [(key, value)])
        return urllib.parse.urlunparse(parts._replace(query=ordered_query, fragment=""))
    return None


class _Sites:
    def sites(self) -> dict[str, str]:
        """The known sites by the names people say."""
        return config()["sites"]

    def is_search_root(self, url: str) -> bool:
        """Whether this root site has its own search results page."""
        return _is_search_root(url)

    def is_private(self, url: str) -> bool:
        """Whether this site belongs to the person and must stay local."""
        return _is_private_search_url(url)

    def search_url(self, url: str | None, query: str) -> str | None:
        """The search-results URL of the site that `url` belongs to."""
        return site_search_url(url, query)

    def play_site(self) -> str | None:
        """The configured site where playback searches happen."""
        value = config().get("play_site")
        return str(value) if value else None


_SITES = _Sites()
