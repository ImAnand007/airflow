from __future__ import annotations

import pytest

from runtime.binding import Binding
from runtime.contextanswer import answer, matches_request
from runtime.snapshot import Element, Snapshot


def snapshot(*elements: Element, texts: list[str] | None = None, **fields: object) -> Snapshot:
    app = fields.pop("app", {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1})

    return Snapshot(app=app, window=fields.pop("window", "Groceries"), elements=list(elements),
                    texts=texts or [], **fields)


def element(identifier: int, label: str, kind: str = "button", **fields: object) -> Element:
    role = fields.pop("role", "AXButton" if kind == "button" else "AXStaticText")

    return Element(id=identifier, role=role, kind=kind, label=label, **fields)


ENGLISH_REQUESTS = [
    ("what's on my screen", "screen"),
    ("What is on the screen?", "screen"),
    ("what can you see on my screen", "screen"),
    ("what's visible", "screen"),
    ("what controls are visible", "controls"),
    ("which controls can i see", "controls"),
    ("show me the visible controls", "controls"),
    ("summarize visible text", "text"),
    ("summarize the visible text on my screen", "text"),
    ("give me a summary of what's visible", "text"),
]

SPANISH_REQUESTS = [
    ("¿Qué hay en mi pantalla?", "screen"),
    ("qué se ve en la pantalla", "screen"),
    ("mostrame qué hay en mi pantalla", "screen"),
    ("qué controles hay visibles", "controls"),
    ("mostrame los controles visibles", "controls"),
    ("cuáles son los controles visibles", "controls"),
    ("resumí el texto visible", "text"),
    ("resumime el texto de la pantalla", "text"),
    ("hacé un resumen de lo que se ve", "text"),
]


@pytest.mark.parametrize("request_text", [case for case, _ in ENGLISH_REQUESTS])
def test_english_context_requests_match_anchored(request_text: str) -> None:
    assert matches_request(request_text, "en")


@pytest.mark.parametrize("request_text", [case for case, _ in SPANISH_REQUESTS])
def test_spanish_context_requests_match_anchored_including_voseo(request_text: str) -> None:
    assert matches_request(request_text, "es")


@pytest.mark.parametrize(("request_text", "code"), [
    ("what's on my screen and open Notes", "en"),
    ("what's on my screen. open Notes", "en"),
    ("summarize visible text and click Save", "en"),
    ("what controls are visible then press it", "en"),
    ("qué hay en mi pantalla y abrí Notas", "es"),
    ("resumí el texto visible, después abrí Notas", "es"),
    ("mostrame los controles visibles y apretá Guardar", "es"),
    ("qué hay para cenar", "es"),
    ("what's on my desktop", "en"),
])
def test_mixed_or_unrelated_requests_are_rejected(request_text: str, code: str) -> None:
    assert not matches_request(request_text, code)


def test_english_and_spanish_patterns_are_not_interchangeable() -> None:
    assert not matches_request("qué hay en mi pantalla", "en")
    assert not matches_request("what's on my screen", "es")
    assert not matches_request("what's on my screen", "fr")


def test_screen_answer_describes_visible_text_and_controls() -> None:
    snap = snapshot(
        element(1, "Add item", "button"),
        element(2, "Search", "searchfield", role="AXSearchField"),
        texts=["Milk", "Eggs"],
    )

    result = answer("what's on my screen", "en", snap)

    assert "Notes" in result and "Groceries" in result
    assert "Milk" in result and "Eggs" in result
    assert "Add item" in result and "Search" in result


def test_spanish_answers_use_localized_text() -> None:
    snap = snapshot(element(1, "Agregar", "button"), texts=["Leche"])

    result = answer("¿Qué hay en mi pantalla?", "es", snap)

    assert "En pantalla" in result and "Texto visible" in result
    assert "Controles visibles" in result and "Leche" in result and "Agregar" in result


def test_visible_controls_answer_lists_only_safe_controls() -> None:
    snap = snapshot(
        element(1, "Save", "button"),
        element(2, "Hidden menu", "menu", role="AXMenuItem"),
        element(3, "Offscreen button", "button", offscreen=True),
        element(4, "Pixel button", "button", seen=True),
        element(5, "Heading", "heading", role="AXHeading"),
        element(6, "Row label", "row", role="AXRow"),
        texts=["Body text"],
    )

    result = answer("what controls are visible", "en", snap)

    assert "Save" in result
    for omitted in ("Hidden menu", "Offscreen button", "Pixel button", "Heading", "Row label", "Body text"):
        assert omitted not in result


def test_summarize_visible_text_uses_text_and_headings_only() -> None:
    snap = snapshot(
        element(1, "Quarterly report", "heading", role="AXHeading"),
        element(2, "Download", "button"),
        texts=["Revenue grew by ten percent."],
    )

    result = answer("summarize visible text", "en", snap)

    assert "Quarterly report" in result and "Revenue grew by ten percent." in result
    assert "Download" not in result


def test_field_values_are_never_included() -> None:
    snap = snapshot(
        element(1, "Search", "searchfield", role="AXSearchField", value="queued query 4821"),
        element(2, "Go", "button"),
        texts=["Welcome back"],
    )

    result = answer("what's on my screen", "en", snap)

    assert "queued query 4821" not in result
    assert "Welcome back" in result and "Go" in result


def test_answers_are_bounded_deduplicated_and_cleaned() -> None:
    texts = [f"Line {index} " + "visible words " * 8 for index in range(8)]
    snap = snapshot(
        *[element(index + 20, f"Button {index}" * 12, "button") for index in range(8)],
        texts=texts + ["Line 0 visible words " * 8],
    )

    result = answer("what's on my screen", "en", snap)

    assert len(result) <= 480
    assert "Line 0" in result
    assert "Line 7" not in result
    assert "Button 7" not in result
    assert result.count("Line 0") == 1


def test_private_app_fails_closed_in_each_language() -> None:
    snap = snapshot(app={"name": "Mail", "bundle_id": "com.apple.mail", "pid": 1}, texts=["Inbox subject"])

    english = answer("what's on my screen", "en", snap)
    spanish = answer("qué hay en mi pantalla", "es", snap)

    assert "Inbox subject" not in english and "Inbox subject" not in spanish
    assert english != spanish
    assert english and spanish


def test_private_site_fails_closed() -> None:
    binding = Binding(window=object(), url="https://www.afip.gob.ar/")
    snap = snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2},
                    binding=binding, texts=["Account balance"])

    result = answer("what's on my screen", "en", snap)

    assert "Account balance" not in result


def test_protected_and_sensitive_screens_fail_closed() -> None:
    secure = snapshot(element(1, "Password", "securefield", role="AXTextField", secure=True),
                      element(2, "Sign in", "button"), texts=["Username"])
    sensitive = snapshot(texts=["Your password is hunter2"])

    for snap in (secure, sensitive):
        result = answer("what's on my screen", "en", snap)
        assert "Password" not in result and "hunter2" not in result and "Sign in" not in result


def test_terminal_screens_fail_closed() -> None:
    terminal = snapshot(app={"name": "Terminal", "bundle_id": "com.apple.Terminal", "pid": 3},
                        texts=["$ echo hello"])
    embedded = snapshot(element(1, "Terminal", "textarea", role="AXTextArea", focused=True), texts=["$ ls"])

    assert "$ echo hello" not in answer("what's on my screen", "en", terminal)
    assert "$ ls" not in answer("summarize visible text", "en", embedded)


@pytest.mark.parametrize("fields", [
    {"scope": "sheet"},
    {"dialog": "dialog"},
    {"context_menu": True},
])
def test_scoped_or_dialog_snapshots_fail_closed(fields: dict[str, object]) -> None:
    snap = snapshot(element(1, "Open", "button"), texts=["Visible body"], **fields)

    result = answer("what's on my screen", "en", snap)

    assert "Visible body" not in result and "Open" not in result


def test_incomplete_snapshots_and_mixed_requests_fail_closed() -> None:
    missing_app = snapshot(app={}, texts=["Visible body"])
    failed_read = snapshot(stats={"error": "no front app"}, texts=["Visible body"])
    empty = snapshot()

    assert "Visible body" not in answer("what's on my screen", "en", missing_app)
    assert "Visible body" not in answer("what's on my screen", "en", failed_read)
    assert answer("what's on my screen", "en", empty)
    assert "Visible body" not in answer("what's on my screen and click Save", "en", snapshot(texts=["Visible body"]))
