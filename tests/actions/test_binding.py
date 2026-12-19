from dataclasses import dataclass

from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.revision import is_same_element
from runtime.actions import Action
from vendor.opendive.mac.walk import walk_window


@dataclass
class Screen:
    window: str | None = "first"
    page: str | None = "tab1"
    url: str = "https://example.org/"

    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXFocusedWindow":
            return self.window
        if name == "AXChildren":
            return [self.page]
        if name == "AXURL":
            return self.url
        return None

    def attr(self, handle: object, name: str) -> object:
        return self.attr_raw(handle, name)


def binding() -> Binding:
    page = {"role": "AXWebArea", "_ax": "tab1", "url": "https://example.org/"}
    return Binding.capture({"_ax": "first", "children": [page]})


def test_the_same_window_and_document_still_match() -> None:
    assert binding().matches(Screen(), 3)


def test_vendor_walk_binds_the_visible_document_instead_of_an_offscreen_tab() -> None:
    class Backend:
        def attrs(self, handle: str, names: list[str]) -> dict[str, object]:
            return {
                "first": {"AXRole": "AXWindow", "AXFrame": [0, 0, 500, 500], "AXChildren": ["hidden", "tab1"]},
                "hidden": {"AXRole": "AXWebArea", "AXFrame": [600, 0, 100, 100]},
                "tab1": {"AXRole": "AXWebArea", "AXURL": "https://example.org/", "AXChildren": ["link"]},
                "link": {"AXRole": "AXLink"},
            }[handle]

    tree, _ = walk_window(Backend(), "first", keep_handles=True)

    assert tree["children"][1]["children"][0]["in_web"]
    assert Binding.capture(tree) == Binding("first", (1,), "tab1", "https://example.org/")


def test_another_window_with_the_same_title_is_stale() -> None:
    assert not binding().matches(Screen(window="second"), 3)


def test_a_duplicate_tab_with_the_same_address_is_stale() -> None:
    assert not binding().matches(Screen(page="tab2"), 3)


def test_navigation_that_reuses_the_accessibility_handle_is_stale() -> None:
    assert not binding().matches(Screen(url="https://example.org/elsewhere"), 3)


def test_a_truncated_url_cannot_prove_that_navigation_did_not_happen() -> None:
    from vendor.opendive.mac.tree import MAX_TEXT

    prefix = "https://example.org/".ljust(MAX_TEXT, "a")
    captured = Binding("first", (0,), "tab1", prefix)

    assert not captured.matches(Screen(url=prefix + "other"), 3)


def test_a_missing_window_or_page_cannot_prove_identity() -> None:
    assert not binding().matches(Screen(window=None), 3)
    assert not binding().matches(Screen(page=None), 3)


def test_a_new_generation_cannot_reuse_a_line_on_a_different_window() -> None:
    original = Snapshot(app={"pid": 1}, binding=binding())
    changed = Snapshot(app={"pid": 1}, binding=Binding.capture({"_ax": "second"}))

    assert not is_same_element(original, changed, Action("key", text="enter"))


def test_a_drawn_target_cannot_change_during_confirmation() -> None:
    from runtime.axtree import Element
    from runtime.executor import STALE, Executor, Result
    from runtime.safety import AllowAll, Risk

    app = {"pid": 7, "bundle_id": "com.apple.Notes"}
    drawn = Element(1, "AXStaticText", "link", "Delete", seen=True, frame=[10, 10, 80, 20])

    class Reader:
        def front(self) -> dict[str, object]:
            return app

    class ScreenExecutor(Executor):
        def _drawn_label(self, snapshot: Snapshot, target: Element) -> str:
            return "Delete account"

        def _do_press(self, action: Action, element: Element, snapshot: Snapshot, risk: Risk) -> Result:
            raise AssertionError("unexpected press")

    executor = ScreenExecutor(Reader(), AllowAll())
    outcome = executor.run(Action("press", target=1), Snapshot(app=app, elements=[drawn]), "en")

    assert outcome.status == STALE
