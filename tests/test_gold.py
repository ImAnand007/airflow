"""The reference answers are made consistent: visible control, whole sums, fair comparison."""
from runtime.axtree import Element, Snapshot
from action.prefilter import keypad_ids
from training import gold as G


def keypad():
    labels = ["7", "8", "9", "Dividir", "4", "5", "6", "Multiplicar", "1", "2", "3", "Sumar", "0", "Punto", "Es igual a", "Modo"]
    els = [Element(id=i + 1, role="AXButton", kind="button", label=l) for i, l in enumerate(labels)]
    els.append(Element(id=17, role="AXMenuItem", kind="menu", label="Visualización > Modo"))
    return Snapshot(app={}, elements=els)


def test_a_whole_sum_ends_with_the_equals_key():
    s = keypad()
    assert G.close_sum(s, ["press #1", "press #12", "press #2"]) == ["press #1", "press #12", "press #2", "press #15"]
    assert G.close_sum(s, ["press #12", "press #5"]) == ["press #12", "press #5"]                    # "add four": not a whole sum
    assert G.close_sum(s, ["press #5", "press #14", "press #6"]) == ["press #5", "press #14", "press #6"]   # 4.5 is a number
    assert G.close_sum(s, ["press #1", "press #12", "press #2", "press #15"])[-1] == "press #15"     # already closed


def test_the_control_in_the_window_is_preferred_to_the_menu_item_with_its_name():
    s = keypad()
    assert G.prefer_visible(s, ["press #17"]) == ["press #16"]
    assert G.same_thing(s, ["press #17", "done"], ["press #16"]) and not G.same_thing(s, ["press #17"], ["press #1"])


def test_every_digit_of_a_keypad_is_a_candidate():
    s = keypad()
    assert keypad_ids(s.elements) == set(range(1, 16))       # digits, operators, point and equals; not "Modo"
    assert keypad_ids(s.elements[:6]) == set()                # three digit buttons are not a keypad


def test_the_split_is_read_from_the_data_file():
    assert "calculator-scientific" in G.heldout() and "calculator-basic" not in G.heldout()
