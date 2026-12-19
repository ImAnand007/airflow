"""The HTML -> screen converter: pure functions over HTML strings, no network.

`training.html_screens` can also fetch pages and save screens, and that part is never run here
(AGENTS.md rule 1: no network from a test). What is tested is the conversion itself: every
element kind with its AX role, the browser's name order, regions, hidden subtrees, the static
texts, the browser shell, malformed HTML, and the catalogue's page list.
"""
from __future__ import annotations

from runtime.axtree import Element, Snapshot
from training import html_screens as H


def snap(html: str, shell: Snapshot | None = None) -> Snapshot:
    return H.snapshot_from_html(html, "https://example.com", shell)


def by_label(s: Snapshot, label: str) -> list[Element]:
    return [e for e in s.elements if e.label == label]


def one(s: Snapshot, label: str) -> Element:
    got = by_label(s, label)
    assert len(got) == 1, [e.line() for e in s.elements]
    return got[0]


def test_every_kind_and_its_ax_role():
    html = """
    <a href="/x">Link</a>
    <button>Button</button>
    <input type="submit" value="Send">
    <div role="button">Role button</div>
    <input type="text" aria-label="Text">
    <input type="email" aria-label="Email">
    <input type="tel" aria-label="Tel">
    <input type="url" aria-label="Url">
    <input type="number" aria-label="Number">
    <input aria-label="Plain">
    <input type="password" aria-label="Pass">
    <div role="textbox" aria-label="Role text"></div>
    <input type="search" aria-label="Search">
    <div role="searchbox" aria-label="Role search"></div>
    <textarea aria-label="Area"></textarea>
    <select aria-label="Select"><option>a</option></select>
    <div role="combobox" aria-label="Combo"></div>
    <div role="listbox" aria-label="List"></div>
    <input type="checkbox" aria-label="Check">
    <div role="checkbox" aria-label="Role check"></div>
    <div role="switch" aria-label="Switch"></div>
    <input type="radio" aria-label="Radio">
    <div role="radio" aria-label="Role radio"></div>
    <div role="tab" aria-label="Tab"></div>
    <summary>Summary</summary>
    <button aria-haspopup="menu">Menu</button>
    """
    s = snap(html)
    expect = {
        "Link": ("link", "AXLink", "", False),
        "Button": ("button", "AXButton", "", False),
        "Send": ("button", "AXButton", "", False),
        "Role button": ("button", "AXButton", "", False),
        "Text": ("textfield", "AXTextField", "", False),
        "Email": ("textfield", "AXTextField", "", False),
        "Tel": ("textfield", "AXTextField", "", False),
        "Url": ("textfield", "AXTextField", "", False),
        "Number": ("textfield", "AXTextField", "", False),
        "Plain": ("textfield", "AXTextField", "", False),
        "Pass": ("securefield", "AXTextField", "", True),
        "Role text": ("textfield", "AXTextField", "", False),
        "Search": ("searchfield", "AXTextField", "AXSearchField", False),
        "Role search": ("searchfield", "AXTextField", "AXSearchField", False),
        "Area": ("textarea", "AXTextArea", "", False),
        "Select": ("popup", "AXPopUpButton", "", False),
        "Combo": ("popup", "AXPopUpButton", "", False),
        "List": ("popup", "AXPopUpButton", "", False),
        "Check": ("checkbox", "AXCheckBox", "", False),
        "Role check": ("checkbox", "AXCheckBox", "", False),
        "Switch": ("checkbox", "AXCheckBox", "", False),
        "Radio": ("radio", "AXRadioButton", "", False),
        "Role radio": ("radio", "AXRadioButton", "", False),
        "Tab": ("tab", "AXRadioButton", "AXTabButton", False),
        "Summary": ("menubutton", "AXMenuButton", "", False),
        "Menu": ("menubutton", "AXMenuButton", "", False),
    }
    for label, (kind, role, subrole, secure) in expect.items():
        e = one(s, label)
        assert (e.kind, e.role, e.subrole, e.secure) == (kind, role, subrole, secure), label
        assert e.in_web is True
    assert [e.id for e in s.elements] == list(range(1, len(s.elements) + 1))


def test_the_page_elements_are_in_web_with_ids_from_one():
    s = snap('<a href="/a">A</a><button>B</button>')
    assert [e.id for e in s.elements] == [1, 2]
    assert all(e.in_web for e in s.elements)
    assert s.app == {"name": "Safari", "bundle_id": "com.apple.Safari"}


def test_aria_label_beats_text_and_text_beats_title():
    s = snap('<a href="/x" aria-label="Aria" title="Title">Text</a>'
             '<a href="/x" title="Title">Text</a>'
             '<a href="/x" title="Title"></a>')
    assert one(s, "Aria").label == "Aria"
    assert one(s, "Text").label == "Text"
    assert one(s, "Title").label == "Title"


def test_placeholder_when_nothing_else_names_a_field():
    s = snap('<input type="text" placeholder="Search here">')
    assert one(s, "Search here").kind == "textfield"


def test_a_button_falls_back_to_its_value():
    s = snap('<input type="button" value="Pulsar">')
    assert one(s, "Pulsar").kind == "button"


def test_an_image_button_uses_its_alt():
    s = snap('<input type="image" alt="Buscar" src="b.png">')
    assert one(s, "Buscar").kind == "button"


def test_label_for_names_a_field():
    s = snap('<label for="q">Buscar</label><input id="q" type="text">')
    e = one(s, "Buscar")
    assert e.kind == "textfield"


def test_a_wrapping_label_names_a_field():
    s = snap('<label>Correo <input type="email"></label>')
    assert one(s, "Correo").kind == "textfield"


def test_aria_labelledby_reads_the_referenced_text():
    s = snap('<span id="a">Hola</span><span id="b">mundo</span>'
             '<button aria-labelledby="a b"></button>')
    assert one(s, "Hola mundo").kind == "button"


def test_image_alt_inside_a_link_names_it():
    s = snap('<a href="/x"><img src="l.png" alt="Logo"></a>')
    assert one(s, "Logo").kind == "link"


def test_an_unnamed_text_field_is_kept_empty_and_other_unnamed_controls_drop():
    s = snap('<input type="text"><a href="/x"></a><button></button><textarea></textarea>')
    assert [e.kind for e in s.elements] == ["textfield", "textarea"]
    assert all(e.label == "" for e in s.elements)


def test_hidden_subtrees_are_skipped():
    html = ('<a href="/a">Visible</a>'
            '<div hidden><a href="/b">Hidden attr</a></div>'
            '<div aria-hidden="true"><a href="/c">Aria hidden</a></div>'
            '<div type="hidden"><a href="/d">Type hidden</a></div>'
            '<div style="display: none"><a href="/e">Display none</a></div>'
            '<div style="visibility:hidden"><a href="/f">Visibility</a></div>')
    assert [e.label for e in snap(html).elements] == ["Visible"]


def test_script_and_style_content_is_not_a_screen():
    html = '<script>var a = 1;</script><style>.x{color:red}</style><p>Visible</p>'
    s = snap(html)
    assert s.elements == []
    assert s.texts == ["Visible"]


def test_noscript_template_svg_and_head_are_skipped():
    html = ('<head><title>T</title><meta charset="utf-8"></head>'
            '<noscript><a href="/n">No</a></noscript>'
            '<template><a href="/t">Tem</a></template>'
            '<svg><a href="/s">Svg</a></svg>'
            '<a href="/y">Yes</a>')
    s = snap(html)
    assert [e.label for e in s.elements] == ["Yes"]
    assert s.window == "T"


def test_disabled_and_aria_disabled_are_not_enabled():
    s = snap('<button disabled>No</button>'
             '<button aria-disabled="true">Also no</button>'
             '<button>Yes</button>')
    assert one(s, "No").enabled is False
    assert one(s, "Also no").enabled is False
    assert one(s, "Yes").enabled is True


def test_regions_by_tag_by_role_and_nested():
    html = ('<nav><a href="/1">Nav</a></nav>'
            '<header><a href="/2">Head</a></header>'
            '<main><a href="/3">Main</a>'
            '<form role="search"><input type="search" aria-label="Go"></form>'
            '<section><a href="/4">In main</a></section></main>'
            '<footer><a href="/5">Foot</a></footer>'
            '<aside><a href="/6">Side</a></aside>'
            '<div role="navigation"><a href="/7">Role nav</a></div>'
            '<main><nav><a href="/8">Deep</a></nav></main>')
    s = snap(html)
    assert one(s, "Nav").region == "navigation"
    assert one(s, "Head").region == "banner"
    assert one(s, "Main").region == "main"
    assert one(s, "Go").region == "search"
    assert one(s, "In main").region == "main"
    assert one(s, "Foot").region == "contentinfo"
    assert one(s, "Side").region == "complementary"
    assert one(s, "Role nav").region == "navigation"
    assert one(s, "Deep").region == "navigation"
    assert snap('<a href="/x">Loose</a>').elements[0].region == ""


def test_texts_are_the_visible_leaves_outside_controls():
    html = ('<h1>Title</h1><p>First paragraph</p>'
            '<div><span>Nested leaf</span></div>'
            '<a href="/x">Link text</a>'
            '<ul><li>Item one</li><li>Item two</li></ul>')
    assert snap(html).texts == ["Title", "First paragraph", "Nested leaf", "Item one", "Item two"]


def test_texts_are_de_duplicated_and_hidden_text_is_not_visible():
    html = '<p>Same</p><p>Same</p><div hidden><p>Hidden</p></div><p>Other</p>'
    assert snap(html).texts == ["Same", "Other"]


def test_at_most_sixty_texts():
    s = snap("".join(f"<p>t{i}</p>" for i in range(100)))
    assert len(s.texts) == 60
    assert s.texts[0] == "t0" and s.texts[-1] == "t59"


def test_labels_collapse_whitespace_and_cut_at_80():
    s = snap('<a href="/x">  hello\n   world  </a><a href="/y">' + "abcdefghij" * 10 + "</a>")
    assert s.elements[0].label == "hello world"
    assert s.elements[1].label == "abcdefghij" * 8


def test_texts_are_cut_at_80():
    assert snap("<p>" + "abcdefghij" * 10 + "</p>").texts == ["abcdefghij" * 8]


def test_the_shell_is_appended_renumbered_and_menus_are_last():
    shell = Snapshot(app={"name": "Safari"}, window="old", elements=[
        Element(id=1, role="AXLink", kind="link", label="Old page link", in_web=True),
        Element(id=2, role="AXButton", kind="button", label="Back"),
        Element(id=3, role="AXMenuItem", kind="menu", label="File > New", shortcut="cmd+n"),
        Element(id=4, role="AXTextField", kind="textfield", label="Address"),
        Element(id=5, role="AXMenuItem", kind="menu", label="Edit > Undo", shortcut="cmd+z"),
    ])
    s = snap('<a href="/x">Page link</a>', shell=shell)
    assert [e.label for e in s.elements] == ["Page link", "Back", "Address", "File > New", "Edit > Undo"]
    assert [e.id for e in s.elements] == [1, 2, 3, 4, 5]
    assert [e.in_web for e in s.elements] == [True, False, False, False, False]
    assert s.window == ""                       # the page has no title; the shell's is not used


def test_unclosed_list_items_do_not_swallow_each_other():
    assert snap("<ul><li>one<li>two</ul>").texts == ["one", "two"]


def test_unclosed_head_does_not_hide_the_page():
    s = snap('<head><title>T</title><body><a href="/x">Link</a>')
    assert [e.label for e in s.elements] == ["Link"]
    assert s.window == "T"


def test_nested_forms_are_kept():
    s = snap('<form><input type="text" aria-label="One">'
             '<form><input type="text" aria-label="Two"></form></form>')
    assert sorted(e.label for e in s.elements) == ["One", "Two"]


def test_malformed_html_never_raises():
    samples = [
        "",
        "<>",
        '<a href="/x">Unclosed',
        "<div><p>one<p>two",
        "<ul><li>a<li>b</ul>",
        '<a href="/x">A</a></a></a>',
        '<a href="/x"',
        '<a href="/x" title="A &amp; B &unknown; C">x',
        '<div style="display:none"><a href="/x">never',
        "<!doctype html><!-- comment --><p>after</p>",
    ]
    for html in samples:
        result = H.snapshot_from_html(html, "https://example.com")
        assert isinstance(result, Snapshot)


def test_the_default_query_is_a_neutral_word():
    assert H.QUERY == "notebook"
    got = dict(H.pages([{"id": "a", "url": "https://a.example", "search": "https://a.example/?q={q}",
                         "search_style": "plus"}]))
    assert got["html-a-search"] == "https://a.example/?q=notebook"


def test_pages_for_the_three_search_styles(monkeypatch):
    monkeypatch.setattr(H, "QUERY", "two words")
    sites = [
        {"id": "a", "url": "https://a.example", "search": "https://a.example/s?q={q}", "search_style": "plus"},
        {"id": "b", "url": "https://b.example", "search": "https://b.example/{q}", "search_style": "dashes"},
        {"id": "c", "url": "https://c.example", "search": "https://c.example/?q={q}", "search_style": "percent"},
        {"id": "d", "url": "https://d.example"},
    ]
    got = dict(H.pages(sites))
    assert got["html-a"] == "https://a.example"
    assert got["html-a-search"] == "https://a.example/s?q=two+words"
    assert got["html-b-search"] == "https://b.example/two-words"
    assert got["html-c-search"] == "https://c.example/?q=two%20words"
    assert "html-d-search" not in got


def test_pages_over_the_real_catalogue_are_unique_and_https():
    import os

    import yaml

    with open(os.path.join(H.ROOT, "data", "sites.yaml"), encoding="utf-8") as f:
        sites = yaml.safe_load(f)
    got = H.pages(sites)
    ids = [sid for sid, _ in got]
    assert len(set(ids)) == len(ids)
    assert all(url.startswith("https://") for _, url in got)


def test_usable_needs_at_least_twelve_named_page_elements():
    def links(n, label=True):
        return [Element(id=i, role="AXLink", kind="link", label=f"L{i}" if label else "", in_web=True)
                for i in range(n)]

    assert H.usable(Snapshot(app={}, elements=links(11))) is False
    assert H.usable(Snapshot(app={}, elements=links(12))) is True


def test_usable_counts_only_named_page_elements():
    els = [Element(id=i, role="AXLink", kind="link", label="", in_web=True) for i in range(20)]
    els.append(Element(id=100, role="AXButton", kind="button", label="Back"))
    assert H.usable(Snapshot(app={}, elements=els)) is False


def test_usable_rejects_a_page_that_is_too_large():
    els = [Element(id=i, role="AXLink", kind="link", label=f"L{i}", in_web=True) for i in range(601)]
    assert H.usable(Snapshot(app={}, elements=els)) is False
