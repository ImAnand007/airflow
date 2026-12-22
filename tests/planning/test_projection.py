from __future__ import annotations

import pytest

from runtime import treediff
from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.request import user_message


def page(elements: list[Element], texts: list[str] | None = None, name: str = "Safari",
         bundle: str = "com.apple.Safari", window: str = "Docs") -> Snapshot:
    return Snapshot(app={"name": name, "bundle_id": bundle}, window=window,
                    elements=list(elements), texts=list(texts or []))


def controls(count: int, first: int = 1, in_web: bool = False) -> list[Element]:
    return [Element(id=i, role="AXButton", kind="button", label=f"Result {i}", in_web=in_web)
            for i in range(first, first + count)]


def web_page(elements: list[Element]) -> Snapshot:
    return page(controls(12, in_web=True) + elements)


def test_a_delta_leaves_out_a_menu_item_the_page_projection_excludes() -> None:
    before = web_page([Element(20, "AXMenuItem", "menu", "History > Show All")])
    after = web_page([Element(20, "AXMenuItem", "menu", "History > Show All", enabled=False)])

    conversation = Conversation("SYS")
    conversation.ask("en", "t", before, [], [], private=False, values=True)
    conversation.answered("done")
    conversation.ask("en", "t", after, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "History > Show All" not in content
    assert "Nothing changed" in content


def test_a_delta_still_reports_a_menu_item_with_a_shortcut() -> None:
    before = page([Element(1, "AXMenuItem", "menu", "File > Save", shortcut="cmd+s")])
    after = page([Element(1, "AXMenuItem", "menu", "File > Save", shortcut="cmd+s", enabled=False)])

    text = treediff.render(treediff.diff(before, after), after)

    assert 'File > Save' in text and "disabled" in text


def test_a_delta_leaves_out_an_element_beyond_the_element_limit() -> None:
    before = page(controls(220))
    after = page(controls(221))

    change = treediff.diff(before, after)

    assert not change.added and not change.removed
    assert "Result 221" not in treediff.render(change, after)


def test_a_delta_leaves_out_text_beyond_the_text_limit() -> None:
    before = page(controls(1), texts=[f"line {i}" for i in range(25)])
    after = page(controls(1), texts=[f"line {i}" for i in range(26)])

    change = treediff.diff(before, after)

    assert not change.texts_added and not change.texts_removed
    assert "line 25" not in treediff.render(change, after)


def test_a_delta_leaves_out_a_menu_item_beyond_the_menu_limit() -> None:
    menus = [Element(i, "AXMenuItem", "menu", f"Menu {i}", shortcut="cmd+m") for i in range(1, 121)]
    before = page(menus)
    after = page(menus + [Element(200, "AXMenuItem", "menu", "Menu 200", shortcut="cmd+m")])

    change = treediff.diff(before, after)

    assert not change.added
    assert "Menu 200" not in treediff.render(change, after)


def test_a_delta_does_not_show_a_value_when_the_projection_hides_values() -> None:
    before = page([Element(1, "AXTextField", "textfield", "Nombre", value="hola.txt")])
    after = page([Element(1, "AXTextField", "textfield", "Nombre", value="chau.txt")])

    change = treediff.diff(before, after, values=False)

    assert not change.changed
    assert "chau.txt" not in treediff.render(change, after)


def test_a_delta_reports_a_changed_value_when_values_are_on() -> None:
    before = page([Element(1, "AXTextField", "textfield", "Nombre", value="hola.txt")])
    after = page([Element(1, "AXTextField", "textfield", "Nombre", value="chau.txt")])

    text = treediff.render(treediff.diff(before, after, values=True), after)

    assert '~ #1 textfield "Nombre" = "chau.txt"' in text
    assert '(was: = "hola.txt")' in text


def test_a_private_delta_keeps_only_control_names() -> None:
    before = page([Element(1, "AXLink", "link", "Account balance", in_web=True)])
    after = page([Element(1, "AXLink", "link", "Account balance", in_web=True, enabled=False)])

    text = treediff.render(treediff.diff(before, after, private=True), after)

    assert "Account balance" not in text
    assert "#1 link disabled" in text and "(was: enabled)" in text


def test_a_delta_reports_a_changed_link_target() -> None:
    before = page([Element(1, "AXLink", "link", "Share", in_web=True, leaves="example.com")])
    after = page([Element(1, "AXLink", "link", "Share", in_web=True, leaves="ads.example.net")])

    text = treediff.render(treediff.diff(before, after), after)

    assert "-> ads.example.net" in text
    assert "(was: -> example.com)" in text


def test_a_delta_reports_a_changed_slider_range() -> None:
    before = page([Element(1, "AXSlider", "slider", "Volume", value_range="0..50")])
    after = page([Element(1, "AXSlider", "slider", "Volume", value_range="0..100")])

    text = treediff.render(treediff.diff(before, after), after)

    assert "range 0..100" in text
    assert "(was: range 0..50)" in text


def test_a_conversation_reports_a_changed_link_and_range() -> None:
    before = page(controls(20) + [Element(21, "AXLink", "link", "Share", leaves="example.com"),
                                  Element(22, "AXSlider", "slider", "Volume", value_range="0..50")])
    after = page(controls(20) + [Element(21, "AXLink", "link", "Share", leaves="ads.example.net"),
                                 Element(22, "AXSlider", "slider", "Volume", value_range="0..100")])

    conversation = Conversation("SYS")
    conversation.ask("en", "t", before, [], [], private=False, values=True)
    conversation.answered("done")
    conversation.ask("en", "t", after, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "Since the last step" in content
    assert "ads.example.net" in content
    assert "range 0..100" in content


def test_a_precomputed_render_is_accepted_by_the_size_check() -> None:
    before = page(controls(12))
    after = page(controls(13))
    change = treediff.diff(before, after)

    rendered = treediff.render(change, after)

    assert treediff.worth_it(change, after, rendered=rendered)
    assert treediff.worth_it(change, after)


def test_a_changed_shortcut_is_not_reported_as_an_unchanged_screen() -> None:
    before = page([Element(1, "AXMenuItem", "menu", "Edit", shortcut="cmd+e")])
    after = page([Element(1, "AXMenuItem", "menu", "Edit", shortcut="cmd+d")])

    assert "cmd+d" in treediff.render(treediff.diff(before, after), after)


def test_incremental_size_comparison_matches_the_rendered_length_at_the_boundary() -> None:
    before = page(controls(200))
    after = page(controls(200), texts=["Line one", "Line two"])
    change = treediff.diff(before, after)
    full_length = len(after.render(change.projection))
    for length in (full_length - 1, full_length, full_length + 1):
        assert treediff.worth_it(change, after, ratio=1.0, rendered="x" * length) == (length < full_length)


def test_a_browser_with_no_page_open_sends_no_titles_of_its_history() -> None:
    history = [Element(i, "AXMenuItem", "menu", f"History > Visited {i}") for i in range(2, 90)]
    new_tab = Element(90, "AXMenuItem", "menu", "File > New Tab", shortcut="cmd+t")
    start = page([Element(1, "AXTextField", "textfield", "Address"), *history, new_tab])

    message = user_message("en", "open my mail", start, [], values=True)

    assert "Visited" not in message
    assert '#90 menu "File &gt; New Tab" cmd+t' in message


@pytest.mark.parametrize(("language", "command", "label"), [
    ("en", "clear the history", "History > Clear History…"),
    ("es", "borrá el historial", "Historial > Borrar historial…"),
])
@pytest.mark.parametrize("controls_count", [12, 90])
def test_a_page_sends_the_menu_item_the_request_names_and_no_title_of_its_history(
        language: str, command: str, label: str, controls_count: int) -> None:
    visited = Element(200, "AXMenuItem", "menu", label.partition(" > ")[0] + " > Visited yesterday")
    screen = page([*controls(controls_count, in_web=True), visited, Element(201, "AXMenuItem", "menu", label)])

    message = user_message(language, command, screen, [], values=True)

    assert f'#201 menu "{label.replace(">", "&gt;")}"' in message
    assert "Visited" not in message


def test_a_screen_with_its_content_withheld_sends_no_menu_item_without_a_shortcut() -> None:
    screen = page([*controls(12, in_web=True), Element(201, "AXMenuItem", "menu", "History > Clear History…")])

    message = user_message("en", "clear the history", screen, [], private=True, values=True)

    assert "Clear History" not in message
