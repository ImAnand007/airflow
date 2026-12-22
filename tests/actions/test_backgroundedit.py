from types import SimpleNamespace

from runtime import backgroundedit

NAME, FIELD = "nueva carpeta", "field"


class FakeAS:
    def __init__(self, nodes):
        self.nodes = nodes
        self.selection_error = -25205
        self.actions = {}
        self.raises = False

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, iter(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        if name not in self.nodes[handle]:
            return self.selection_error, None
        return 0, self.nodes[handle][name]


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.reads = []
        self.ignored = set()
        self.refusals = {}
        self.AS = FakeAS(self.nodes)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle, name):
        self.reads.append(name)
        return self.nodes.get(handle, {}).get(name)

    attr_raw = attr

    def set_attr(self, handle, name, value):
        self.sets.append((handle, name, value))
        if name in self.refusals:
            return self.refusals[name]
        node = self.nodes.setdefault(handle, {})
        if name in self.ignored:
            return 0
        if name == "AXSelectedText":
            before, chosen = str(node.get("AXValue") or ""), str(node.get("AXSelectedText") or "")
            at = before.find(chosen) if chosen else -1
            if at >= 0:
                node["AXValue"] = before[:at] + str(value) + before[at + len(chosen):]
        node[name] = value
        return 0


def a_field(ax, value="sin título", selected=None, **extra):
    ax.nodes[FIELD] = {"AXRole": "AXTextField", "AXValue": value, **extra}
    if selected is not None:
        ax.nodes[FIELD]["AXSelectedText"] = selected


def an_edit(stop=lambda: False, text=NAME):
    return backgroundedit.TextChange(FIELD, text, stop)


def test_a_plain_text_field_is_an_editor_that_can_be_written():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.is_text_editor(ax, FIELD) is True


def test_a_secure_field_is_never_an_editor():
    ax = FakeAX()
    a_field(ax, AXSubrole="AXSecureTextField")

    assert backgroundedit.is_text_editor(ax, FIELD) is False


def test_a_control_that_does_not_hold_text_is_not_an_editor():
    ax = FakeAX()
    ax.nodes[FIELD] = {"AXRole": "AXTextField"}

    assert backgroundedit.is_text_editor(ax, FIELD) is False


def test_a_control_of_another_role_is_not_an_editor():
    ax = FakeAX()
    ax.nodes[FIELD] = {"AXRole": "AXButton", "AXValue": "Archivo"}

    assert backgroundedit.is_text_editor(ax, FIELD) is False


def test_keys_over_a_selection_of_the_whole_value_leave_nothing_behind():
    ax = FakeAX()
    a_field(ax, value="informe.txt", selected="informe.txt")

    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado.txt") is False


def test_a_pre_selected_start_the_text_completes_takes_the_whole_value():
    ax = FakeAX()
    a_field(ax, value="informe.txt", selected="informe")

    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado") is False
    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado.txt") is True


def test_a_selection_inside_the_value_stands_for_its_own_part():
    ax = FakeAX()
    a_field(ax, value="borrador-informe.txt", selected="informe")

    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado.txt") is False


def test_a_field_that_names_no_selection_takes_no_whole_value():
    ax = FakeAX()
    a_field(ax, value="informe.txt")

    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado.txt") is False


def test_a_secure_field_is_not_probed_for_its_value():
    ax = FakeAX()
    a_field(ax, value="secreto", selected="secreto", AXSubrole="AXSecureTextField")
    ax.reads.clear()

    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "revisado") is False
    assert "AXValue" not in ax.reads and "AXSelectedText" not in ax.reads


def test_a_selection_that_could_be_elsewhere_takes_no_whole_value():
    ax = FakeAX()
    a_field(ax, value="abc abc", selected="abc")

    assert backgroundedit.has_text_carrying_the_tail("abc abc", "abc", "xyz abc") is False
    assert backgroundedit.would_keys_repeat_the_tail(ax, FIELD, "xyz abc") is False


def test_a_name_is_put_in_the_whole_field_and_read_back():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_text(ax, an_edit()) is True
    assert ax.sets == [(FIELD, "AXValue", NAME)] and ax.nodes[FIELD]["AXValue"] == NAME


def test_the_selected_part_of_a_name_is_typed_over_and_the_rest_is_kept():
    ax = FakeAX()
    a_field(ax, value="informe.txt", selected="informe")

    assert backgroundedit.replace_text(ax, an_edit()) is True
    assert ax.sets == [(FIELD, "AXSelectedText", NAME)]
    assert ax.nodes[FIELD]["AXValue"] == NAME + ".txt"


def test_a_text_that_carries_the_unselected_tail_writes_the_whole_field():
    ax = FakeAX()
    a_field(ax, value="informe.txt", selected="informe")

    assert backgroundedit.replace_text(ax, an_edit(text="revisado.txt")) is True
    assert ax.sets == [(FIELD, "AXValue", "revisado.txt")]
    assert ax.nodes[FIELD]["AXValue"] == "revisado.txt"


def test_a_selection_inside_the_value_is_replaced_even_when_the_text_carries_the_tail():
    ax = FakeAX()
    a_field(ax, value="borrador-informe.txt", selected="informe")

    assert backgroundedit.replace_text(ax, an_edit(text="revisado.txt")) is True
    assert ax.sets == [(FIELD, "AXSelectedText", "revisado.txt")]
    assert ax.nodes[FIELD]["AXValue"] == "borrador-revisado.txt.txt"


def test_a_selected_text_that_appears_twice_is_replaced_where_it_sits():
    ax = FakeAX()
    a_field(ax, value="abc abc", selected="abc")

    assert backgroundedit.replace_text(ax, an_edit(text="xyz abc")) is True
    assert ax.sets == [(FIELD, "AXSelectedText", "xyz abc")]


def test_a_secure_field_is_never_written():
    ax = FakeAX()
    a_field(ax, AXSubrole="AXSecureTextField")

    assert backgroundedit.replace_text(ax, an_edit()) is None
    assert ax.sets == []


def test_an_empty_text_is_not_written():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_text(ax, an_edit(text="")) is None
    assert ax.sets == []


def test_a_name_that_does_not_read_back_is_reported_and_never_written_again():
    ax = FakeAX()
    a_field(ax)
    ax.ignored.add("AXValue")

    assert backgroundedit.replace_text(ax, an_edit()) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)] and ax.nodes[FIELD]["AXValue"] == "sin título"


def test_an_edit_the_user_stopped_before_the_write_touches_nothing():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_text(ax, an_edit(stop=lambda: True)) is False
    assert ax.sets == []


def test_takeover_after_the_write_prevents_further_actions():
    ax = FakeAX()
    a_field(ax)
    stops = iter([False, True])

    assert backgroundedit.replace_text(ax, an_edit(stop=lambda: next(stops))) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)]


def test_a_control_that_refuses_the_value_is_not_written_twice():
    ax = FakeAX()
    a_field(ax)
    ax.refusals["AXValue"] = -25205

    assert backgroundedit.replace_text(ax, an_edit()) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)]


def test_an_api_that_cannot_answer_offers_no_action():
    ax = FakeAX()
    a_field(ax)
    ax.AS = SimpleNamespace()

    assert backgroundedit.is_text_editor(ax, FIELD) is True
    assert backgroundedit.replace_text(ax, an_edit()) is False


def test_a_selection_timeout_never_replaces_the_whole_name():
    accessibility = FakeAX()
    a_field(accessibility, value="report.txt", selected="report")
    accessibility.refusals["AXSelectedText"] = -25204

    assert backgroundedit.replace_text(accessibility, an_edit()) is False
    assert accessibility.sets == [(FIELD, "AXSelectedText", NAME)]


def test_an_unreadable_selection_is_not_an_unsupported_selection():
    accessibility = FakeAX()
    a_field(accessibility, value="report.txt")
    accessibility.AS.selection_error = -25204

    assert backgroundedit.replace_text(accessibility, an_edit()) is False
    assert not accessibility.sets


def test_a_repeated_selection_preserves_the_extension():
    accessibility = FakeAX()
    a_field(accessibility, value="txt.txt", selected="txt")

    assert backgroundedit.replace_text(accessibility, an_edit()) is True
    assert accessibility.nodes[FIELD]["AXValue"] == NAME + ".txt"
