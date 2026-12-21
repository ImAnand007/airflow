import pytest

from runtime.background import deliver
from runtime.background.text import read_text_state
from runtime.effects import Effect, TextState, insertion_effect, replacement_effect

from .background_fakes import FakeAS, FakeAX, a_field, ports, typing_request


class NativeRange:
    def __init__(self, location, length):
        self._numbers = (location, length)

    def numbers(self):
        return self._numbers

    def __str__(self):
        return "<AXValue>"


class NativeRangeAS(FakeAS):
    kAXValueCFRangeType = 4

    def AXValueGetType(self, value):
        return self.kAXValueCFRangeType

    def AXValueGetValue(self, value, kind, output):
        return True, value.numbers()


class NativeRangeAX(FakeAX):
    def __init__(self):
        super().__init__()
        self.AS = NativeRangeAS(self.nodes)

    def set_attr(self, handle, name, value):
        if name != "AXSelectedText":
            return super().set_attr(handle, name, value)
        self.sets.append((handle, name, value))
        node = self.nodes[handle]
        location, length = node["AXSelectedTextRange"].numbers()
        units = str(node.get("AXValue") or "").encode("utf-16-le")
        head = units[:location * 2].decode("utf-16-le")
        tail = units[(location + length) * 2:].decode("utf-16-le")
        node["AXValue"] = head + str(value) + tail
        inserted = len(str(value).encode("utf-16-le")) // 2
        node["AXSelectedTextRange"] = NativeRange(location + inserted, 0)
        node["AXSelectedText"] = ""
        return 0


def test_a_long_field_insertion_is_verified_without_building_every_value():
    value = "a" * 100_000
    before = TextState(value=value)
    after = TextState(value=value[:50_000] + "mundo" + value[50_000:])

    assert insertion_effect(before, after, "mundo") is Effect.VERIFIED


def test_a_long_field_partial_insertion_is_classified_partial():
    value = "a" * 100_000
    before = TextState(value=value)
    after = TextState(value=value + "mun")

    assert insertion_effect(before, after, "mundo") is Effect.PARTIAL


def test_an_equal_insertion_without_an_observable_change_is_unchanged():
    before = TextState(value="mundo", selected="mundo", selection=(0, 5))
    after = TextState(value="mundo", selected="mundo", selection=(0, 5))

    assert insertion_effect(before, after, "mundo") is Effect.UNCHANGED


def test_an_equal_insertion_with_a_moved_caret_is_verified():
    before = TextState(value="mundo", selected="mundo", selection=(0, 5))
    after = TextState(value="mundo", selected="", selection=(5, 0))

    assert insertion_effect(before, after, "mundo") is Effect.VERIFIED


def test_an_insertion_with_the_caret_after_the_text_is_verified():
    before = TextState(value="hola", selected="", selection=(4, 0))
    after = TextState(value="holamundo", selected="", selection=(9, 0))

    assert insertion_effect(before, after, "mundo") is Effect.VERIFIED


def test_an_insertion_with_the_caret_elsewhere_is_not_verified():
    before = TextState(value="hola", selected="", selection=(4, 0))
    after = TextState(value="holamundo", selected="", selection=(0, 0))

    assert insertion_effect(before, after, "mundo") is Effect.UNCERTAIN


def test_an_equal_whole_replacement_without_an_observable_change_is_unchanged():
    before = TextState(value="mundo", selected="mundo", selection=(0, 5))
    after = TextState(value="mundo", selected="mundo", selection=(0, 5))

    assert replacement_effect(before, after, "mundo") is Effect.UNCHANGED


def test_an_equal_whole_replacement_with_a_changed_selection_is_verified():
    before = TextState(value="mundo", selected="mundo", selection=(0, 5))
    after = TextState(value="mundo", selected="", selection=(5, 0))

    assert replacement_effect(before, after, "mundo") is Effect.VERIFIED


def test_a_native_range_value_is_decoded_through_the_injected_services():
    ax = NativeRangeAX()
    a_field(ax, value="hola 😀 mundo", selected="")
    ax.nodes["f"]["AXSelectedTextRange"] = NativeRange(7, 0)

    assert read_text_state(ax, "f").selection == (6, 0)

    outcome = deliver(typing_request(), ports(ax))

    assert outcome.effect is Effect.VERIFIED
    assert ax.nodes["f"]["AXValue"] == "hola 😀mundo mundo"


@pytest.mark.parametrize("range_value", [(1, 0), (0, 1), (1, 2), (0, 4), (-1, 0)])
def test_a_malformed_utf16_boundary_is_not_a_selection(range_value):
    ax = FakeAX()
    a_field(ax, value="😀a", selected="")
    ax.nodes["f"]["AXSelectedTextRange"] = range_value

    assert read_text_state(ax, "f").selection is None


@pytest.mark.parametrize("selection", [None, (1, 0)])
@pytest.mark.parametrize("observed", ["aXYb", "aXb"])
def test_same_length_unrelated_edit_is_neither_verified_nor_partial(
        selection: tuple[int, int] | None, observed: str) -> None:
    before = TextState(value="ab", selection=selection)
    assert insertion_effect(before, TextState(value=observed), "uv") is Effect.UNCERTAIN


def test_losing_the_selection_alone_is_not_proof_of_replacement() -> None:
    before = TextState(value="ab", selected="ab", selection=(0, 2))
    after = TextState(value="ab")
    assert insertion_effect(before, after, "ab") is not Effect.VERIFIED
    assert replacement_effect(before, after, "ab") is not Effect.VERIFIED
