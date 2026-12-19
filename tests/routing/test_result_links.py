from runtime.axtree import Element, Snapshot
from runtime.live import LiveCommand
from runtime.result_links import ResultLinkRules, rank_result_links


def link(
    identifier: int,
    label: str,
    href: str = "",
    *,
    region: str = "main",
    offscreen: bool = False,
    enabled: bool = True,
    in_web: bool = True,
    kind: str = "link",
    leaves: str = "",
) -> Element:
    return Element(
        id=identifier,
        role="AXLink",
        kind=kind,
        label=label,
        in_web=in_web,
        href=href,
        region=region,
        offscreen=offscreen,
        enabled=enabled,
        leaves=leaves,
    )


def rules(
    *,
    outward: bool = False,
    skip: tuple[str, ...] = (),
    minimum_label_chars: int = 22,
    result_path: str = "",
) -> ResultLinkRules:
    return ResultLinkRules(outward, skip, minimum_label_chars, result_path)


def test_result_links_keep_page_order_and_drop_chrome_short_and_duplicate_labels() -> None:
    elements = [
        link(7, "Chrome result with a long enough title", "https://example.com/chrome", region="banner"),
        link(1, "Filter chip", "https://example.com/filter"),
        link(2, "First result with a long enough title", "https://example.com/first"),
        link(3, "First result with a long enough title", "https://example.com/copy"),
        link(4, "Second result with a long enough title", "https://example.com/second"),
        link(5, "Navigation result with enough title", "https://example.com/navigation", region="navigation"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(), 1)] == [2, 4]


def test_short_main_results_fall_back_to_eight_characters_before_chrome() -> None:
    elements = [
        link(1, "Chrome candidate with a long title", "https://example.com/chrome", region="search"),
        link(2, "Short hit", "https://example.com/short"),
        link(3, "Tiny", "https://example.com/tiny"),
        link(4, "Another hit", "https://example.com/another"),
    ]
    chrome_and_tiny = [
        link(5, "Chrome candidate with a long title", "https://example.com/other", region="banner"),
        link(6, "Tiny", "https://example.com/tiny"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(), 1)] == [2, 4]
    assert rank_result_links(chrome_and_tiny, rules(), 1) == []


def test_external_results_keep_first_link_for_each_repeated_address() -> None:
    elements = [
        link(1, "https://one.example/path", "https://one.example/page", leaves="one.example"),
        link(2, "First result title for one", "https://one.example/page", leaves="one.example"),
        link(3, "https://two.example/path", "https://two.example/page", leaves="two.example"),
        link(4, "Second result title for two", "https://two.example/page", leaves="two.example"),
        link(5, "Single result with a long enough title", "https://three.example/page", leaves="three.example"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(outward=True), 1)] == [1, 3]


def test_external_repetition_falls_back_when_too_few_addresses_repeat() -> None:
    elements = [
        link(1, "Short title", "https://one.example/page", leaves="one.example"),
        link(2, "Other short", "https://one.example/page", leaves="one.example"),
        link(3, "Unique result with a long enough title", "https://two.example/page", leaves="two.example"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(outward=True), 2)] == [1, 3]


def test_result_path_keeps_only_matching_links_when_enough_match() -> None:
    elements = [
        link(1, "Channel card with a long enough title", "https://video.example/channel"),
        link(2, "Video result with a long enough title", "https://video.example/watch?v=1"),
        link(3, "Second video with a long enough title", "https://video.example/watch?v=2"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(result_path="/watch"), 2)] == [2, 3]
    assert [element.id for element in rank_result_links(elements, rules(result_path="/watch"), 3)] == [1, 2, 3]


def test_skip_parts_exclude_matching_links() -> None:
    elements = [
        link(1, "Article result with a long enough title", "https://wiki.example/wiki/Article"),
        link(2, "Skipped notice with a long enough title", "https://wiki.example/wiki/Especial:Recent"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(skip=("/wiki/Especial:",)), 1)] == [1]


def test_hidden_non_web_disabled_and_leaving_links_are_excluded() -> None:
    elements = [
        link(1, "Visible result with a long enough title", "https://example.com/visible"),
        link(2, "Offscreen result with enough title", "https://example.com/offscreen", offscreen=True),
        link(3, "Disabled result with enough title", "https://example.com/disabled", enabled=False),
        link(4, "App result with a long enough title", "https://example.com/app", in_web=False),
        link(5, "Button result with a long enough title", "https://example.com/button", kind="button"),
        link(6, "Leaving result with a long enough title", "https://example.com/leaving", leaves="elsewhere.example"),
    ]

    assert [element.id for element in rank_result_links(elements, rules(), 1)] == [1]


def test_the_live_method_applies_search_rules_and_returns_outward_for_ordinal_zero() -> None:
    snap = Snapshot(app={"name": "Chrome"}, elements=[
        link(1, "https://one.example/path", "https://one.example/page", leaves="one.example", region=""),
        link(2, "First result title for one", "https://one.example/page", leaves="one.example", region=""),
    ])

    links, outward = LiveCommand._result_links(None, snap, "https://duckduckgo.com/?q=x", 0)

    assert outward is True
    assert [element.id for element in links] == [1]


def test_the_live_method_applies_wiki_skip_and_path_for_ordinal_zero() -> None:
    snap = Snapshot(app={"name": "Chrome"}, elements=[
        link(1, "Article result with a long enough title", "https://es.wikipedia.org/wiki/Article"),
        link(2, "Skipped notice with a long enough title", "https://es.wikipedia.org/wiki/Especial:Recent"),
    ])

    links, outward = LiveCommand._result_links(
        None, snap, "https://es.wikipedia.org/w/index.php?search=Spinetta", 0
    )

    assert outward is False
    assert [element.id for element in links] == [1]
