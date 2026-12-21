from runtime import look, surface, vision
from runtime.binding import Binding
from runtime.snapshot import Element, Snapshot

APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
PAGE = Binding("window", (0,), "page", "https://example.test/")
TOOLBAR_LABELS = ("Back", "Forward", "Reload", "Share", "Bookmarks", "Extensions", "Downloads", "Profile")
PAGE_FRAME = [0.0, 0.0, 1000.0, 800.0]


def toolbar() -> list[Element]:
    return [Element(index + 1, "AXButton", "button", label, frame=[index * 40.0, 0.0, 30.0, 30.0])
            for index, label in enumerate(TOOLBAR_LABELS)]


def web_button(identifier: int, label: str, **fields: object) -> Element:
    return Element(identifier, "AXButton", "button", label, frame=[10.0, 200.0, 30.0, 30.0],
                   in_web=True, **fields)


def browser_snapshot(*body: Element, binding: Binding | None = PAGE) -> Snapshot:
    return Snapshot(app=APP, window="Page", binding=binding, elements=[*toolbar(), *body])


def test_dense_browser_toolbar_does_not_hide_an_empty_page_from_local_ocr() -> None:
    snapshot = browser_snapshot()

    assert vision.needed(snapshot) and look.is_needed(snapshot)


def test_a_canvas_page_keeps_local_ocr_needed_despite_the_toolbar() -> None:
    canvas = Element(9, "AXImage", "canvas", surface.surface_label(PAGE_FRAME), frame=list(PAGE_FRAME),
                     in_web=True, region="main")
    snapshot = browser_snapshot(canvas)

    assert vision.needed(snapshot) and look.is_needed(snapshot)


def test_a_normal_web_tree_does_not_ask_for_local_ocr_because_of_the_toolbar() -> None:
    body = [web_button(index + 9, f"Action {index}", region="main") for index in range(6)]
    snapshot = browser_snapshot(*body)

    assert not vision.needed(snapshot) and not look.is_needed(snapshot)


def test_page_chrome_controls_do_not_count_as_workable_page_content() -> None:
    chrome = [web_button(index + 9, f"Section {index}", region="navigation") for index in range(8)]
    snapshot = browser_snapshot(*chrome)

    assert vision.needed(snapshot)


def test_disabled_and_offscreen_web_controls_do_not_suppress_ocr() -> None:
    body = [web_button(index + 9, f"Action {index}", region="main",
                       enabled=index % 2 == 0, offscreen=index % 2 == 1) for index in range(8)]
    snapshot = browser_snapshot(*body)

    assert vision.needed(snapshot)


def test_native_app_controls_still_count_without_a_web_document() -> None:
    elements = [Element(index + 1, "AXButton", "button", f"Control {index}") for index in range(8)]
    rich = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3}, elements=elements)

    assert not vision.needed(rich) and vision.needed(Snapshot(app=rich.app, elements=elements[:2]))


def test_local_ocr_adds_page_text_when_the_toolbar_is_dense() -> None:
    canvas = Element(9, "AXImage", "canvas", surface.surface_label(PAGE_FRAME), frame=list(PAGE_FRAME),
                     in_web=True, region="main")
    snapshot = browser_snapshot(canvas)

    added = vision.augment(snapshot, grab=lambda pid: (object(), PAGE_FRAME),
                           read=lambda *args: [("Draw", [0.1, 0.2, 0.2, 0.1])], allowed=lambda: True)

    assert added == 1 and [element.label for element in snapshot.elements if element.seen] == ["Draw"]


def test_an_unreadable_browser_page_never_reads_pixels() -> None:
    snapshot = browser_snapshot(binding=Binding("window"))
    reads: list[object] = []

    added = vision.augment(snapshot, grab=lambda pid: (object(), PAGE_FRAME),
                           read=lambda *args: reads.append(args) or [], allowed=lambda: True)

    assert added == 0 and reads == []


def test_pointing_on_a_sparse_web_page_is_allowed_despite_the_dense_toolbar() -> None:
    class Image:
        size = (992, 576)

    snapshot = browser_snapshot()
    found = vision.point_at(snapshot, object(), "press the icon",
                            grab=lambda pid: (Image(), PAGE_FRAME),
                            locate=lambda image, target: ((500.0, 500.0), (1000.0, 1000.0)),
                            nameless=lambda reader, pid, x, y: False, allowed=lambda: True)

    assert found is not None and found.seen
