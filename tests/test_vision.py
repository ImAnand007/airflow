"""What is read from the window's pixels becomes elements with a place; fakes for the screen."""
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from runtime import capacity, pointwords, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, STALE, STOPPED, Executor
from runtime.safety import AllowAll, DenyAll

REASONING_START = "<" + "think" + ">"
REASONING_END = "<" + "/think" + ">"
CAPABLE_POLICY = capacity.settings(lambda: 16 * capacity.GIGABYTE)


@pytest.fixture(autouse=True)
def pointer_stack_not_installed(monkeypatch):
    """The pointer stack is optional: no test of this file may import it (CI has none of them)."""
    for module in ("torch", "torchvision", "transformers"):
        monkeypatch.setitem(sys.modules, module, None)


def snap(n=0):
    els = [Element(id=i + 1, role="AXButton", kind="button", label=f"b{i}") for i in range(n)]
    return Snapshot(app={"pid": 7, "bundle_id": "x", "name": "Old App"}, elements=els)


FOUND = [("Inicio Monotributo Facturación", [0.1, 0.0, 0.6, 0.05]), ("Monotributo", [0.3, 0.0, 0.2, 0.05]),
         ("b0", [0.5, 0.5, 0.1, 0.1]), ("Monotributo", [0.3, 0.0, 0.2, 0.05])]


def grab(pid):
    return object(), [100.0, 200.0, 1000.0, 800.0]


def test_a_window_with_almost_nothing_in_its_tree_needs_to_be_looked_at():
    assert vision.needed(snap(2)) and not vision.needed(snap(12))


def test_text_becomes_elements_placed_on_the_screen():
    s = snap(1)
    added = vision.augment(s, grab=grab, read=lambda image, *a: FOUND, allowed=lambda: True)
    new = [e for e in s.elements if e.seen]
    assert added == 2 and [e.label for e in new] == ["Inicio Monotributo Facturación", "Monotributo"]   # b0 has a real element; no duplicates
    assert new[1].frame == [400.0, 200.0, 200.0, 40.0] and new[1].id == 3 and new[1].handle is None
    assert vision.augment(s, grab=grab, read=lambda image, *a: FOUND, allowed=lambda: True) == 0        # once per snapshot


def test_nothing_is_added_without_the_permission_to_look():
    s = snap(1)
    assert vision.augment(s, grab=grab, read=lambda image, *a: FOUND, allowed=lambda: False) == 0 and len(s.elements) == 1


def test_what_was_read_from_the_screen_is_never_in_what_a_cloud_model_is_given():
    s = snap(1)
    vision.augment(s, grab=grab, read=lambda image, *a: FOUND, allowed=lambda: True)
    assert "Monotributo" in s.serialize() and "Monotributo" not in s.serialize(private=True)


def test_an_element_that_was_seen_is_clicked_where_it_is_and_still_passes_the_gate(monkeypatch):
    from runtime import executor
    clicks = []
    reads = []

    def read_point(reader, pid, x, y):
        reads.append((x, y))
        return pointwords.Under(words="Monotributo" if x == 500.0 else "Eliminar")

    monkeypatch.setattr(executor.keys, "click", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(executor.keys, "glide_to", lambda *a, **k: True)
    s = snap(0)
    s.add([Element(id=1, role="AXStaticText", kind="link", label="Monotributo", frame=[400.0, 200.0, 200.0, 40.0], seen=True),
                   Element(id=2, role="AXStaticText", kind="link", label="Eliminar", frame=[10.0, 10.0, 50.0, 20.0], seen=True)])
    r = Executor(object(), AllowAll(), read_point=read_point).run(parse_line("press #1"), s, "es")
    assert (r.status, r.fallback) == (DONE, "pixel") and clicks == [(500.0, 220.0)]
    assert reads == [(500.0, 220.0)]
    r = Executor(object(), DenyAll(), read_point=read_point).run(parse_line("press #2"), s, "es")
    assert r.status == "refused" and len(clicks) == 1                # "Eliminar" read from the pixels still asks
    assert reads == [(500.0, 220.0)]


def click_setup(monkeypatch):
    from runtime import executor
    clicks = []
    monkeypatch.setattr(executor.keys, "click", lambda x, y: clicks.append((x, y)))
    monkeypatch.setattr(executor.keys, "glide_to", lambda *a, **k: True)
    return clicks


def seen_snapshot(label="Save"):
    screen = snap(0)
    screen.add([Element(id=1, role="AXStaticText", kind="link", label=label,
                        frame=[400.0, 200.0, 200.0, 40.0], seen=True)])
    return screen


@pytest.mark.parametrize("under", [pointwords.Under(words="Delete"), pointwords.Under(words="Save | Delete"),
                                   pointwords.Under(words=""), pointwords.Under(readable=False),
                                   pointwords.Under(inside=False)])
def test_a_stale_safe_ocr_label_cannot_click_in_the_same_window(monkeypatch, under):
    clicks = click_setup(monkeypatch)
    r = Executor(object(), AllowAll(), read_point=lambda *_: under).run(parse_line("press #1"), seen_snapshot(), "es")

    assert r.status == STALE and clicks == []


def test_a_seen_click_reads_the_point_only_after_the_glide(monkeypatch):
    clicks = click_setup(monkeypatch)
    reads = []

    def read_point(reader, pid, x, y):
        reads.append((x, y, list(clicks)))
        return pointwords.Under(words="Save")

    ex = Executor(object(), AllowAll(), read_point=read_point)
    r = ex.run(parse_line("press #1"), seen_snapshot(), "es")

    assert r.status == DONE and clicks == [(500.0, 220.0)]
    assert reads == [(500.0, 220.0, [])]


def test_a_front_change_during_the_fresh_read_is_stale(monkeypatch):
    clicks = click_setup(monkeypatch)

    class Reader:
        def __init__(self):
            self.app = {"pid": 7, "bundle_id": "x", "name": "Old App"}

        def front(self):
            return self.app

    reader = Reader()

    def read_point(*_args):
        reader.app = {"pid": 8, "bundle_id": "y", "name": "Other App"}
        return pointwords.Under(words="Save")

    r = Executor(reader, AllowAll(), read_point=read_point).run(parse_line("press #1"), seen_snapshot(), "es")

    assert r.status == STALE and clicks == []


def test_a_stop_during_the_fresh_read_stops_the_click(monkeypatch):
    from runtime.safety import StopFlag
    clicks = click_setup(monkeypatch)
    stop = StopFlag()

    def read_point(*_args):
        stop.set()
        return pointwords.Under(words="Save")

    r = Executor(object(), AllowAll(), stop, read_point=read_point).run(parse_line("press #1"), seen_snapshot(), "es")

    assert r.status == STOPPED and clicks == []


# ------------------------------------------------------------------ pointing at an icon
def test_locating_an_icon_without_torch_says_so_once(monkeypatch, capsys):
    monkeypatch.setattr(vision, "_UNAVAILABLE_REPORTED", False)
    monkeypatch.setattr(vision, "_pointing_dependencies_present", lambda: False)

    assert vision.locate(object(), "tocá el tacho", policy=CAPABLE_POLICY) is None
    first = capsys.readouterr().err
    assert vision.locate(object(), "tocá el tacho", policy=CAPABLE_POLICY) is None
    assert capsys.readouterr().err == ""
    assert "torch" in first


def test_pointing_needs_torchvision_besides_torch_and_transformers():
    installed = {"torch", "transformers"}

    def find_spec(name):
        return object() if name in installed else None

    assert not vision._pointing_dependencies_present(find_spec)

    installed.add("torchvision")

    assert vision._pointing_dependencies_present(find_spec)


def test_the_models_answer_is_read_after_its_reasoning():
    reasoning = "I look at the toolbar. " + REASONING_END
    assert vision.parse_point(reasoning + ' {"x":181,"y":47}') == (181.0, 47.0)
    assert vision.parse_point("one " + REASONING_END + " two " + REASONING_END + " [130, 911]") == (130.0, 911.0)
    assert vision.parse_point("I cannot do that") is None and vision.parse_point('{"x": "left"}') is None


def test_a_point_written_before_the_reasoning_is_read():
    """The shape Holo answers in, and Holo stays selectable with `pointer_model`."""
    answer = '{"x":181,"y":47}  ' + REASONING_START + " I look at the toolbar " + REASONING_END + "  To solve this problem ..."

    assert vision.parse_point(answer) == (181.0, 47.0)


def test_a_point_after_the_reasoning_wins_over_one_before_it():
    assert vision.parse_point("[1, 2] " + REASONING_END + " the bin is at [130, 911]") == (130.0, 911.0)


def test_a_number_only_the_reasoning_mentions_is_not_a_point():
    assert vision.parse_point("the bin is at [130, 911] " + REASONING_END) is None
    assert vision.parse_point(REASONING_START + " the bin is at [130, 911] " + REASONING_END) is None
    assert vision.parse_point("the bin is at [130, 911] " + REASONING_END + " and nowhere else") is None


def test_a_point_is_read_from_either_json_shape():
    assert vision.parse_point('{"x": 853, "y": 514}') == (853.0, 514.0)
    assert vision.parse_point('{"x":853,"y":514}') == (853.0, 514.0)
    assert vision.parse_point('{ "x": [853, 514] }') == (853.0, 514.0)
    assert vision.parse_point('Sure: {"x": 853, "y": 514} is where it is') == (853.0, 514.0)
    assert vision.parse_point('{"x":181}') is None


def test_a_point_or_a_box_is_read_from_a_list():
    assert vision.parse_point("[130, 911]") == (130.0, 911.0)
    assert vision.parse_point("[130,911]") == (130.0, 911.0)
    assert vision.parse_point("the button is at [120, 880, 160, 940], there") == (140.0, 910.0)


def test_an_answer_that_carries_something_that_is_not_a_number_is_not_a_point():
    assert vision.parse_point('[120, "unknown", 880]') is None
    assert vision.parse_point('{"x": 120, "y": "unknown"}') is None
    assert vision.parse_point('{"x": [120, "unknown"], "y": 880}') is None
    assert vision.parse_point("[120, 880, 160, true]") is None
    assert vision.parse_point("[120, 880, 160]") is None
    assert vision.parse_point("[120, 880, 160, 940, 5]") is None


def test_an_answer_with_lists_in_both_x_and_y_is_not_a_point():
    assert vision.parse_point('{"x": [120, 5000], "y": [880, 900]}') is None
    assert vision.parse_point('{"x": [120, 880], "y": [900, 1000]}') is None
    assert vision.parse_point('{"x": [120, 880, 160, 940]}') is None
    assert vision.parse_point('{"x": 120, "y": [880, 900]}') is None


def test_a_number_outside_the_grid_is_not_a_point():
    assert vision.parse_point("[-5, 200]") is None
    assert vision.parse_point('{"x": 1001, "y": 2}') is None
    assert vision.parse_point("[120, 880, 160, 1040]") is None
    assert vision.parse_point("[1500, 300]", grid=(2000.0, 2000.0)) == (1500.0, 300.0)


def test_a_point_in_the_resized_image_lands_on_the_screen():
    # the model saw the window 992 wide; the window is 1200 points wide and starts at (100, 50)
    assert vision.to_screen((181.0, 47.0), (992.0, 576.0), [100.0, 50.0, 1200.0, 700.0]) == (100 + 181 / 992 * 1200, 50 + 47 / 576 * 700)


class FakeImage:
    size = (992, 576)


def point(snap_, nameless, found=((181.0, 47.0), (992.0, 576.0))):
    return vision.point_at(snap_, object(), "tocá el tacho", grab=lambda pid: (FakeImage(), [100.0, 50.0, 1200.0, 700.0]),
                           locate=lambda image, target: found, nameless=lambda reader, pid, x, y: nameless, allowed=lambda: True)


def test_a_point_is_used_when_it_lands_on_a_control_without_a_name():
    el = point(snap(12), True)
    assert el is not None and el.seen and el.label == "tocá el tacho"
    assert abs(el.frame[0] + 12 - (100 + 181 / 992 * 1200)) < 0.1


def test_a_point_on_something_that_has_a_name_or_on_nothing_is_not_trusted():
    assert point(snap(12), False) is None             # a rich window, and the point is on a named control: no guess
    assert point(snap(2), False) is not None          # a window that describes almost nothing: the eyes are all there is
    assert point(snap(12), True, found=None) is None  # the model gave no point
    assert point(snap(12), True, found=((5000.0, 47.0), (992.0, 576.0))) is None      # outside the window


# ---------------------------------------------------------- which model, asked how, on which grid
PROFILES = {"inclusionAI/UI-Venus-1.5-2B": {"prompt": 'click on "{target}"', "grid": [1000, 1000]},
            "Hcompany/Holo-3.1-0.8B": {"prompt": "target is {target}", "grid": [1000, 1000]}}
PROFILES_WITHOUT_HOLO = {"inclusionAI/UI-Venus-1.5-2B": {"prompt": 'click on "{target}"', "grid": [1000, 1000]}}


def test_the_default_pointer_is_ui_venus_on_a_1024_side():
    assert vision.DEFAULTS["pointer_model"] == "inclusionAI/UI-Venus-1.5-2B"
    assert vision.DEFAULTS["pointer_side"] == 1024


def test_each_pointer_model_is_asked_its_own_way():
    prompt, grid = vision.pointer_profile("inclusionAI/UI-Venus-1.5-2B")
    asked = prompt.replace("{target}", "the bin")

    assert asked.startswith('Outline the position corresponding to the instruction: click on "the bin".')
    assert asked.endswith("The output should be only [x1,y1,x2,y2].")
    assert grid == (1000.0, 1000.0)


def test_a_pointer_model_with_no_entry_is_asked_the_way_holo_is():
    assert vision.pointer_profile("some/unknown-model") == vision.pointer_profile(vision.HOLO_MODEL)


def test_the_question_kept_in_code_for_holo_is_the_one_in_the_data_file():
    assert vision.pointer_profile(vision.HOLO_MODEL) == (vision.HOLO_PROFILE["prompt"], vision.DEFAULT_GRID)


def test_a_profile_map_with_no_holo_entry_asks_the_selected_model(monkeypatch):
    monkeypatch.setattr(vision, "settings", lambda: {"pointers": PROFILES_WITHOUT_HOLO})

    assert vision.pointer_profile("inclusionAI/UI-Venus-1.5-2B") == ('click on "{target}"', (1000.0, 1000.0))


def test_with_no_entry_for_holo_either_the_question_kept_in_code_is_used(monkeypatch):
    monkeypatch.setattr(vision, "settings", lambda: {"pointers": PROFILES_WITHOUT_HOLO})

    prompt, grid = vision.pointer_profile("some/unknown-model")

    assert prompt == vision.HOLO_PROFILE["prompt"] and "{target}" in prompt
    assert grid == (1000.0, 1000.0)


def test_a_configuration_with_no_pointers_map_asks_the_way_holo_is(monkeypatch):
    monkeypatch.setattr(vision, "settings", lambda: {})

    assert vision.pointer_profile("some/unknown-model") == (vision.HOLO_PROFILE["prompt"], vision.DEFAULT_GRID)
    assert vision.pointer_profile("inclusionAI/UI-Venus-1.5-2B") == (vision.HOLO_PROFILE["prompt"], vision.DEFAULT_GRID)


def settings_with_grid(grid):
    return {"pointers": {"a/model": {"prompt": "p {target}", "grid": grid},
                         vision.HOLO_MODEL: {"prompt": "h {target}", "grid": [1000, 1000]}}}


def test_a_grid_that_is_not_two_positive_numbers_is_ignored_once(monkeypatch, capsys):
    monkeypatch.setattr(vision, "_GRID_REPORTED", False)
    monkeypatch.setattr(vision, "settings", lambda: settings_with_grid([0, 1000]))

    assert vision.pointer_profile("a/model") == ("p {target}", (1000.0, 1000.0))

    first = capsys.readouterr().err

    assert vision.pointer_profile("a/model")[1] == (1000.0, 1000.0)
    assert capsys.readouterr().err == ""
    assert "grid" in first


@pytest.mark.parametrize("grid", [[0, 1000], [-1, 1000], [1000], [float("inf"), 1000], ["1000", 1000], None])
def test_a_grid_that_is_not_two_positive_numbers_is_not_read_on(monkeypatch, grid):
    monkeypatch.setattr(vision, "_GRID_REPORTED", False)
    monkeypatch.setattr(vision, "settings", lambda: settings_with_grid(grid))

    assert vision.pointer_profile("a/model")[1] == (1000.0, 1000.0)


class FakePicture:
    def __init__(self, width, height):
        self.size = (width, height)
        self.resized = None

    def resize(self, size):
        self.resized = size
        return FakePicture(*size)


class FakeInputs(dict):
    def to(self, device):
        return self


class FakeTorch:
    def no_grad(self):
        return nullcontext()


class FakeProcessor:
    def __init__(self, answer, chat_template=""):
        self.answer = answer
        self.chat_template = chat_template
        self.messages = None
        self.arguments = None

    def apply_chat_template(self, messages, **kwargs):
        self.messages = messages
        self.arguments = kwargs
        return FakeInputs({"input_ids": SimpleNamespace(shape=(1, 3))})

    def decode(self, tokens, skip_special_tokens=True):
        return self.answer


class FakeModel:
    def __init__(self):
        self.seen = {}

    def generate(self, **inputs):
        self.seen = inputs
        return [[7, 7, 7, 7]]


def locate_with(monkeypatch, cfg, answer="[120, 880, 160, 940]", template=""):
    processor, model, loads = FakeProcessor(answer, template), FakeModel(), []

    def load(name):
        loads.append(name)
        return {"name": name, "processor": processor, "model": model, "device": "cpu", "torch": FakeTorch()}

    monkeypatch.setattr(vision, "_POINTER", {})
    monkeypatch.setattr(vision, "_pointing_dependencies_present", lambda: True)
    monkeypatch.setattr(vision, "settings", lambda: cfg)
    monkeypatch.setattr(vision, "_load_pointer", load)
    return processor, model, loads


def cfg_for(model, pointers=PROFILES, side=1024):
    return {"pointer_model": model, "pointer_side": side, "pointers": pointers}


def test_locate_reads_the_centre_of_a_box_on_the_models_grid(monkeypatch):
    processor, model, _ = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"))

    found = vision.locate(FakePicture(1000, 600), "tocá el tacho", policy=CAPABLE_POLICY)

    assert found == ((140.0, 910.0), (1000.0, 1000.0))
    assert model.seen["max_new_tokens"] == 32
    assert processor.messages[0]["content"][1]["text"] == 'click on "tocá el tacho"'


def test_the_picture_given_to_the_model_is_downscaled_to_pointer_side(monkeypatch):
    processor, _, _ = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"))

    vision.locate(FakePicture(2000, 1000), "tocá el tacho", policy=CAPABLE_POLICY)

    assert processor.messages[0]["content"][0]["image"].size == (1024, 512)


def test_a_picture_smaller_than_pointer_side_is_not_enlarged(monkeypatch):
    processor, _, _ = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"))
    picture = FakePicture(500, 300)

    vision.locate(picture, "tocá el tacho", policy=CAPABLE_POLICY)

    assert processor.messages[0]["content"][0]["image"] is picture and picture.resized is None


def test_the_pointer_model_is_loaded_once_and_kept(monkeypatch):
    _, _, loads = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"))

    vision.locate(FakePicture(800, 600), "one", policy=CAPABLE_POLICY)
    vision.locate(FakePicture(800, 600), "two", policy=CAPABLE_POLICY)

    assert loads == ["inclusionAI/UI-Venus-1.5-2B"]


def test_changing_pointer_model_loads_and_asks_the_new_one(monkeypatch):
    cfg = cfg_for("inclusionAI/UI-Venus-1.5-2B")
    processor, _, loads = locate_with(monkeypatch, cfg)

    vision.locate(FakePicture(800, 600), "one", policy=CAPABLE_POLICY)
    cfg["pointer_model"] = "Hcompany/Holo-3.1-0.8B"
    vision.locate(FakePicture(800, 600), "two", policy=CAPABLE_POLICY)

    assert loads == ["inclusionAI/UI-Venus-1.5-2B", "Hcompany/Holo-3.1-0.8B"]
    assert processor.messages[0]["content"][1]["text"] == "target is two"


def test_thinking_is_asked_off_of_a_model_whose_template_reads_the_flag(monkeypatch):
    reading = "{%- if enable_thinking is defined and enable_thinking is true %}a{%- endif %}"
    processor, _, _ = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"), template=reading)

    vision.locate(FakePicture(800, 600), "one", policy=CAPABLE_POLICY)

    assert processor.arguments["enable_thinking"] is False


def test_a_model_whose_template_does_not_read_the_flag_is_not_given_it(monkeypatch):
    processor, _, _ = locate_with(monkeypatch, cfg_for("inclusionAI/UI-Venus-1.5-2B"))

    vision.locate(FakePicture(800, 600), "one", policy=CAPABLE_POLICY)

    assert "enable_thinking" not in processor.arguments


def test_the_configured_pointer_not_on_this_mac_points_with_holo_and_says_so_once(monkeypatch, capsys):
    processor, model, loads = FakeProcessor("[120, 880, 160, 940]"), FakeModel(), []

    def load(name):
        loads.append(name)
        if name != vision.HOLO_MODEL:
            raise OSError("not on this Mac")
        return {"name": name, "processor": processor, "model": model, "device": "cpu", "torch": FakeTorch()}

    monkeypatch.setattr(vision, "_POINTER", {})
    monkeypatch.setattr(vision, "_SUBSTITUTED_REPORTED", False)
    monkeypatch.setattr(vision, "_pointing_dependencies_present", lambda: True)
    monkeypatch.setattr(vision, "settings", lambda: cfg_for("inclusionAI/UI-Venus-1.5-2B"))
    monkeypatch.setattr(vision, "_load_pointer", load)

    assert vision.locate(FakePicture(800, 600), "tocá el tacho", policy=CAPABLE_POLICY) == (
        (140.0, 910.0), (1000.0, 1000.0))
    assert loads == ["inclusionAI/UI-Venus-1.5-2B", vision.HOLO_MODEL]
    assert processor.messages[0]["content"][1]["text"] == "target is tocá el tacho"
    first = capsys.readouterr().err
    assert vision.HOLO_MODEL in first
    vision.locate(FakePicture(800, 600), "again", policy=CAPABLE_POLICY)
    assert capsys.readouterr().err == ""


def test_with_no_pointer_model_on_this_mac_pointing_is_unavailable_once(monkeypatch, capsys):
    loads = []

    def load(name):
        loads.append(name)
        raise OSError("not on this Mac")

    monkeypatch.setattr(vision, "_POINTER", {})
    monkeypatch.setattr(vision, "_MISSING_REPORTED", False)
    monkeypatch.setattr(vision, "_pointing_dependencies_present", lambda: True)
    monkeypatch.setattr(vision, "settings", lambda: cfg_for("inclusionAI/UI-Venus-1.5-2B"))
    monkeypatch.setattr(vision, "_load_pointer", load)

    assert vision.locate(FakePicture(800, 600), "one", policy=CAPABLE_POLICY) is None
    first = capsys.readouterr().err
    assert vision.locate(FakePicture(800, 600), "two", policy=CAPABLE_POLICY) is None
    assert capsys.readouterr().err == ""
    assert "setup_models.sh" in first
    assert loads == ["inclusionAI/UI-Venus-1.5-2B", vision.HOLO_MODEL, "inclusionAI/UI-Venus-1.5-2B", vision.HOLO_MODEL]


def test_loading_a_pointer_model_reads_only_what_is_on_this_mac(monkeypatch):
    calls = []

    class FakeLoaded:
        def to(self, device):
            return self

        def eval(self):
            return self

    class FakeAutoModel:
        @staticmethod
        def from_pretrained(name, **kwargs):
            calls.append(("model", name, kwargs))
            return FakeLoaded()

    class FakeAutoProcessor:
        @staticmethod
        def from_pretrained(name, **kwargs):
            calls.append(("processor", name, kwargs))
            return object()

    fake_torch = SimpleNamespace(backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: False)),
                                 float16="f16", float32="f32")
    fake_transformers = SimpleNamespace(AutoModelForImageTextToText=FakeAutoModel, AutoProcessor=FakeAutoProcessor)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    vision._load_pointer("some/model")

    assert [call[2]["local_files_only"] for call in calls] == [True, True]
