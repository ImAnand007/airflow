from types import SimpleNamespace

from runtime import backgroundedit

NAME, FIELD = "nueva carpeta", "field"


class FakeAS:
    def __init__(self, nodes):
        self.nodes = nodes
        self.selection_error = -25205
        self.actions = {}
        self.performed = []
        self.problem = 0
        self.raises = False

    def AXUIElementCopyActionNames(self, handle, _):
        return 0, iter(self.actions.get(handle, []))

    def AXUIElementCopyAttributeValue(self, handle, name, output):
        if name not in self.nodes[handle]:
            return self.selection_error, None
        return 0, self.nodes[handle][name]

    def AXUIElementPerformAction(self, handle, action):
        if self.raises:
            raise ValueError("no such action")
        self.performed.append((handle, action))
        return self.problem


class FakeAX:
    def __init__(self):
        self.nodes = {}
        self.sets = []
        self.ignored = set()
        self.refusals = {}
        self.AS = FakeAS(self.nodes)

    def attrs(self, handle, names):
        node = self.nodes.get(handle, {})
        return {name: node[name] for name in names if name in node}

    def attr(self, handle, name):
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


def a_field(ax, value="sin título", selected=None, actions=("AXConfirm", "AXCancel"), **extra):
    ax.nodes[FIELD] = {"AXRole": "AXTextField", "AXParent": "cell", "AXValue": value, **extra}
    ax.nodes["cell"] = {"AXRole": "AXCell"}
    if selected is not None:
        ax.nodes[FIELD]["AXSelectedText"] = selected
    ax.AS.actions[FIELD] = list(actions)


def an_edit(stop=lambda: False, text=NAME):
    return backgroundedit.NameEdit(FIELD, text, stop)


def test_a_name_is_put_in_the_whole_field_and_read_back():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_name(ax, an_edit()) is True
    assert ax.sets == [(FIELD, "AXValue", NAME)] and ax.nodes[FIELD]["AXValue"] == NAME


def test_the_selected_part_of_a_name_is_typed_over_and_the_rest_is_kept():
    ax = FakeAX()
    a_field(ax, value="informe.txt", selected="informe")

    assert backgroundedit.replace_name(ax, an_edit()) is True
    assert ax.sets == [(FIELD, "AXSelectedText", NAME)]
    assert ax.nodes[FIELD]["AXValue"] == NAME + ".txt"


def test_a_control_without_the_confirm_action_is_not_edited():
    ax = FakeAX()
    a_field(ax, actions=("AXCancel",))

    assert backgroundedit.replace_name(ax, an_edit()) is None
    assert ax.sets == []


def test_a_secure_field_is_never_edited():
    ax = FakeAX()
    a_field(ax, AXSubrole="AXSecureTextField")

    assert backgroundedit.replace_name(ax, an_edit()) is None
    assert ax.sets == []


def test_a_control_that_does_not_hold_text_is_not_a_name_field():
    ax = FakeAX()
    ax.nodes[FIELD], ax.AS.actions[FIELD] = {"AXRole": "AXTextField"}, ["AXConfirm"]

    assert backgroundedit.replace_name(ax, an_edit()) is None


def test_an_empty_name_is_not_written():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_name(ax, an_edit(text="")) is None
    assert ax.sets == []


def test_a_name_that_does_not_read_back_is_cancelled_and_never_written_again():
    ax = FakeAX()
    a_field(ax)
    ax.ignored.add("AXValue")

    assert backgroundedit.replace_name(ax, an_edit()) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)]
    assert ax.AS.performed == [(FIELD, "AXCancel")] and ax.nodes[FIELD]["AXValue"] == "sin título"


def test_an_edit_the_user_stopped_before_the_write_touches_nothing():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.replace_name(ax, an_edit(stop=lambda: True)) is False
    assert ax.sets == [] and ax.AS.performed == []


def test_takeover_after_the_write_prevents_further_actions():
    ax = FakeAX()
    a_field(ax)
    stops = iter([False, True])

    assert backgroundedit.replace_name(ax, an_edit(stop=lambda: next(stops))) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)]
    assert ax.AS.performed == []


def test_a_control_that_refuses_the_value_is_not_written_twice():
    ax = FakeAX()
    a_field(ax)
    ax.refusals["AXValue"] = -25205

    assert backgroundedit.replace_name(ax, an_edit()) is False
    assert ax.sets == [(FIELD, "AXValue", NAME)] and ax.AS.performed == []


def test_an_api_that_cannot_answer_offers_no_action():
    ax = FakeAX()
    a_field(ax)
    ax.AS = SimpleNamespace()

    assert backgroundedit.is_inline_editor(ax, FIELD) is False
    assert backgroundedit.replace_name(ax, an_edit()) is None
    assert backgroundedit.confirm(ax, FIELD) is False and backgroundedit.cancel(ax, FIELD) is False


def test_an_api_that_answers_with_an_error_code_offers_no_action():
    ax = FakeAX()
    a_field(ax)
    ax.AS = SimpleNamespace(AXUIElementCopyActionNames=lambda handle, _: -25205)

    assert backgroundedit.can_confirm(ax, FIELD) is False
    assert backgroundedit.replace_name(ax, an_edit()) is None


def test_confirm_and_cancel_use_the_controls_own_actions():
    ax = FakeAX()
    a_field(ax)

    assert backgroundedit.confirm(ax, FIELD) is True
    assert backgroundedit.cancel(ax, FIELD) is True
    assert ax.AS.performed == [(FIELD, "AXConfirm"), (FIELD, "AXCancel")]


def test_an_action_the_control_does_not_list_is_never_performed():
    ax = FakeAX()
    a_field(ax, actions=())

    assert backgroundedit.confirm(ax, FIELD) is False
    assert ax.AS.performed == []


def test_a_confirm_the_api_cannot_perform_is_not_a_commit():
    ax = FakeAX()
    a_field(ax)
    ax.AS.problem = -25204

    assert backgroundedit.confirm(ax, FIELD) is False


def test_a_confirm_the_api_raises_for_is_not_a_commit():
    ax = FakeAX()
    a_field(ax)
    ax.AS.raises = True

    assert backgroundedit.confirm(ax, FIELD) is False


def test_a_selection_timeout_never_replaces_the_whole_name() -> None:
    accessibility = FakeAX()
    a_field(accessibility, value="report.txt", selected="report")
    accessibility.refusals["AXSelectedText"] = -25204

    assert backgroundedit.replace_name(accessibility, an_edit()) is False
    assert accessibility.sets == [(FIELD, "AXSelectedText", NAME)]


def test_an_unreadable_selection_is_not_an_unsupported_selection() -> None:
    accessibility = FakeAX()
    a_field(accessibility, value="report.txt")
    accessibility.AS.selection_error = -25204

    assert backgroundedit.replace_name(accessibility, an_edit()) is False
    assert not accessibility.sets


def test_a_repeated_selection_preserves_the_extension() -> None:
    accessibility = FakeAX()
    a_field(accessibility, value="txt.txt", selected="txt")

    assert backgroundedit.replace_name(accessibility, an_edit()) is True
    assert accessibility.nodes[FIELD]["AXValue"] == NAME + ".txt"


def test_a_failed_action_query_does_not_authorize_cached_actions() -> None:
    accessibility = FakeAX()
    accessibility.AS = SimpleNamespace(AXUIElementCopyActionNames=lambda handle, output: (-25204, ["AXConfirm"]))

    assert not backgroundedit.can_confirm(accessibility, FIELD)
