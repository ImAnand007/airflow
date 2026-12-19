from __future__ import annotations

import re
import urllib.parse
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from . import hosts
from .lang import fold
from .snapshot import Element

_CHROME_REGIONS = ("banner", "navigation", "search", "contentinfo", "complementary", "form")
_SHORT_LABEL_CHARS = 8


@dataclass(frozen=True)
class ResultLinkRules:
    outward: bool
    skip_parts: tuple[str, ...]
    minimum_label_chars: int
    result_path: str = ""


def rank_result_links(elements: Sequence[Element], rules: ResultLinkRules, ordinal: int) -> list[Element]:
    """Rank a page's result links in page order.

    Args:
        elements: Elements of the front page.
        rules: Site rules and label threshold for this page.
        ordinal: Requested result position, where zero wants the first result.

    Returns:
        Result links ordered as they appear on the page.
    """
    minimum_count = max(ordinal, 1)
    candidates = [element for element in elements if _is_candidate(element, rules)]
    minimum_label_chars = rules.minimum_label_chars
    if rules.outward:
        candidates, minimum_label_chars = _keep_repeated_hrefs(candidates, minimum_count, minimum_label_chars)
    candidates = _filter_by_path(candidates, rules.result_path, minimum_count)
    pool = _select_pool(candidates, minimum_label_chars, minimum_count)

    return _deduplicate(pool, rules.outward)


def _is_candidate(element: Element, rules: ResultLinkRules) -> bool:
    if not element.in_web or element.kind != "link" or not element.enabled or element.offscreen:
        return False
    if bool(element.leaves) != rules.outward:
        return False

    return not any(part in element.href for part in rules.skip_parts)


def _keep_repeated_hrefs(
    elements: Sequence[Element], minimum_count: int, minimum_label_chars: int
) -> tuple[list[Element], int]:
    counts: dict[str, int] = {}
    for element in elements:
        counts[element.href] = counts.get(element.href, 0) + (1 if len(element.label) >= _SHORT_LABEL_CHARS else 0)
    repeated = [element for element in elements if element.href and counts[element.href] >= 2]
    if len({element.href for element in repeated}) < minimum_count:
        return list(elements), minimum_label_chars

    return repeated, _SHORT_LABEL_CHARS


def _filter_by_path(elements: Sequence[Element], result_path: str, minimum_count: int) -> list[Element]:
    if not result_path:
        return list(elements)
    matching = [element for element in elements if result_path in element.href]
    if len(matching) < minimum_count:
        return list(elements)

    return matching


def _select_pool(elements: Sequence[Element], minimum_label_chars: int, minimum_count: int) -> list[Element]:
    main = [element for element in elements if element.region == "main"]
    if not main:
        return [element for element in elements
                if element.region not in _CHROME_REGIONS and len(element.label) >= minimum_label_chars]
    pool = [element for element in main if len(element.label) >= minimum_label_chars]
    if len(pool) < minimum_count:
        return [element for element in main if len(element.label) >= _SHORT_LABEL_CHARS]

    return pool


def site_name(href: str, address_endings: Collection[str]) -> str:
    """The name a site goes by in its address: openai for https://www.openai.com/research,
    arca for https://www.arca.gob.ar."""
    text = href.strip()

    try:
        parsed = urllib.parse.urlsplit(text)
        host = hosts.canonical_url_host(text)
    except ValueError:
        return ""

    if parsed.scheme not in ("http", "https"):
        return ""

    if parsed.username is not None or parsed.password is not None:
        return ""

    parts = [part for part in host.split(".") if part and part != "www"]
    while len(parts) > 1 and (len(parts[-1]) <= 3 or parts[-1] in address_endings):
        parts.pop()

    return parts[-1] if parts else ""


def site_name_candidates(text: str, app_words: Iterable[str]) -> set[str]:
    """Site names a spoken request may refer to, from its words and adjacent word pairs."""
    words = re.findall(r"[^\W_]+", fold(text))[1:]
    nouns = set(app_words)
    said = {word for word in words if len(word) >= 4 and word not in nouns}
    said |= {first + second for first, second in zip(words, words[1:]) if len(first + second) >= 4}

    return said


def _deduplicate(elements: Sequence[Element], outward: bool) -> list[Element]:
    seen: set[str] = set()
    links: list[Element] = []
    for element in elements:
        key = element.href if outward and element.href else element.label
        if key in seen:
            continue
        seen.add(key)
        links.append(element)

    return links
