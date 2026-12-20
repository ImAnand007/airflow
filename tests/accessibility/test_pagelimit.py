from runtime import pagetext
from tests.accessibility.test_pagetext import Reader, node, window


def test_cap_one_oversized_accessibility_paragraph_and_report_the_omission() -> None:
    huge = "x" * (pagetext.MAX_CHARS + 5000)
    tree = window(node(children=[node("AXStaticText", value=huge)]),
                  node(children=[node("AXStaticText", value="Later")]))
    got = pagetext.read(Reader({"title": "", "tree": tree}))

    assert got["truncated"] is True
    assert got["text"] == f"{huge[:pagetext.MAX_CHARS]}\n{pagetext.TRUNCATED}"


def test_a_first_paragraph_exactly_at_the_limit_stays_intact() -> None:
    exact = "y" * pagetext.MAX_CHARS
    tree = window(node("AXStaticText", value=exact))
    assert pagetext.text_of(tree) == exact
