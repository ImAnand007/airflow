from collections.abc import Callable, Iterator

import pytest

from runtime import axtree, pointwords
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll
from tests.support.menufakes import FakeAX, FakeReader, Hands, menu_under, snap

PICTURE_CORNER = [10.0, 20.0, 800.0, 600.0]
ROW_FRAME = [100.0, 100.0, 300.0, 20.0]


class SpotMenuAX(FakeAX):
    def __init__(self, nodes: dict) -> None:
        super().__init__(nodes)
        self.spot: tuple[float, float] | None = None
        self.opened = False
        self.points: list[tuple[float, float]] = []

    def element_at(self, pid: int, x: float, y: float) -> str | None:
        self.points.append((x, y))
        if self.opened and (x, y) == self.spot:
            return "spot"
        return None


class SpotHands(Hands):
    def __init__(self, on_click: Callable[[], None]) -> None:
        super().__init__()
        self.on_click = on_click

    def click(self, x, y, count=1, should_stop=None, button="left", settle_s=0.04) -> bool:
        clicked = super().click(x, y, count=count, should_stop=should_stop, button=button, settle_s=settle_s)
        self.on_click()
        return clicked


def readable_point(_reader: object, _pid: int | None, _x: float, _y: float) -> pointwords.Under:
    return pointwords.Under(readable=True, inside=True, words="", name="")


@pytest.fixture(autouse=True)
def clean_context_menu() -> Iterator[None]:
    axtree.forget_context_menu()
    yield
    axtree.forget_context_menu()


def row_element(frame: list[float]) -> Element:
    return Element(id=1, role="AXRow", kind="row", label="informe.txt", frame=frame, handle="row")


def test_a_point_menu_hit_tests_the_clicked_point_from_the_picture_corner() -> None:
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"}}
    ax = SpotMenuAX(nodes)
    reader = FakeReader(nodes)
    reader.ax = ax
    clicked_point = (160.0, 110.0)

    def opens_menu() -> None:
        menu_under(nodes, "spot", ["Comprimir"])
        ax.spot = clicked_point
        ax.opened = True

    hands = SpotHands(opens_menu)
    executor = Executor(reader, AllowAll(), input_device=hands, read_point=readable_point)
    executor.point_origin = list(PICTURE_CORNER)

    result = executor.run(parse_line("menu #1 150 90"), snap(row_element(list(ROW_FRAME))), "es")

    assert result.status == DONE and result.detail == "its menu is open"
    assert hands.clicks == [(160.0, 110.0, "right")]
    assert clicked_point in ax.points
    assert axtree.context_menu_owners() == ["row", "spot"]


def test_a_point_menu_hit_tests_the_negative_clicked_point_with_a_picture_corner() -> None:
    nodes = {"row": {"AXRole": "AXRow", "AXTitle": "informe.txt"}}
    ax = SpotMenuAX(nodes)
    reader = FakeReader(nodes)
    reader.ax = ax
    clicked_point = (-150.0, -140.0)

    def opens_menu() -> None:
        menu_under(nodes, "spot", ["Comprimir"])
        ax.spot = clicked_point
        ax.opened = True

    hands = SpotHands(opens_menu)
    executor = Executor(reader, AllowAll(), input_device=hands, read_point=readable_point)
    executor.point_origin = [-300.0, -250.0, 800.0, 600.0]

    result = executor.run(parse_line("menu #1 150 110"), snap(row_element([-200.0, -150.0, 300.0, 20.0])), "es")

    assert result.status == DONE and result.detail == "its menu is open"
    assert hands.clicks == [(-150.0, -140.0, "right")]
    assert clicked_point in ax.points
    assert axtree.context_menu_owners() == ["row", "spot"]
