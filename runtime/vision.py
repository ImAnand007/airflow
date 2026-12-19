"""Reading the window with the eyes, for apps and pages that do not describe themselves.

The agent finds things through the accessibility tree. Some programs expose almost nothing
there (custom-drawn interfaces, old web pages built from images and unlabeled blocks), and
then there is nothing to choose from. This module looks at the pixels of the front window,
reads the text in them with the text recogniser that ships with macOS (Vision, on this Mac;
no model to download, nothing leaves the computer) and adds what it finds to the snapshot as
elements with a place on the screen. They go through the same shortlist, selector and safety
gate as any other element; the executor clicks them at their coordinates, since they have no
accessibility handle.

    if vision.needed(snap):
        vision.augment(snap)          # snap.elements grows; the new ones have seen=True

Controls that are only an icon have no text to read. For those there is `point_at`: a small
vision model that runs on this Mac (UI-Venus 1.5, 2B, Apache 2.0, or another selected with
`pointer_model`, as Holo 3.1, 0.8B, was) is shown the window and the request and answers with a
point. It is the last thing tried before anything leaves the Mac,
it takes about two seconds, and since such a model always answers with some point, the point
is only used when what lies under it is a control without a name (which is what an icon button
is to the accessibility tree) or the window describes almost nothing at all. Reading the
window's text needs no model (the system's own recogniser); only `point_at` does, and without
torch, transformers and torchvision it is unavailable, with one line saying so.

The words read from the screen are content, not control names: elements with `seen=True`
are never part of what is sent to a cloud model (runtime/axtree.py, private serialization).

macOS asks once for the Screen Recording permission. Without it the capture shows only the
desktop, `available()` is False and nothing is added.
"""
from __future__ import annotations

import importlib.util
import math
import re
import sys
import threading
import time

from . import capacity
from . import ground, groundboard, lang as L, ocrprivacy
from .axtree import Element, Snapshot
from .coordinates import DEFAULT_GRID, _is_number, parse_point
from .host.recognition import (available, focused_frame as focused_frame, grab, read_text,
                               the_focused as the_focused, to_pil, window_numbered as window_numbered,
                               window_of as window_of)
from .measurement import Measurement
from .measurement.local import PointerCall

DEFAULTS = {"min_elements": 6, "max_elements": 120, "max_words_per_line": 8, "min_confidence": 0.4,
            "languages": ["es-ES", "en-US"], "pointing": True, "pointer_model": "inclusionAI/UI-Venus-1.5-2B",
            # On the same 179 named controls UI-Venus was right 101 times at 768 px, 126 at 896 and
            # 135 at 1024, a median answer taking 995, 1248 and 1509 ms: lowering it costs clicks.
            "pointer_side": 1024}
# A pointer model with no entry in the `pointers` map of data/fast.yaml is asked the way Holo is.
HOLO_MODEL = "Hcompany/Holo-3.1-0.8B"
# The question and grid Holo was measured with, for a profile map that leaves its entry out.
HOLO_PROFILE = {"prompt": ('Localize an element on the GUI image according to the provided target and output a click '
                           'position. You must output a valid JSON following the format: {"x": int, "y": int}. '
                           'Your target is: {target}'),
                "grid": DEFAULT_GRID}
# Roles a nameless thing under the pointer may have for it to count as "an icon one can press".
PRESSABLE_ROLES = {"AXButton", "AXImage", "AXCheckBox", "AXRadioButton", "AXMenuButton", "AXPopUpButton", "AXDisclosureTriangle",
                   "AXCell", "AXToolbar", "AXGroup", "AXUnknown", "AXLink", "AXTabGroup", "AXSlider"}
_POINTER: dict = {}
_POINTER_LOCK = threading.Lock()
_UNAVAILABLE_REPORTED = False
_DISABLED_REPORTED = False
_SUBSTITUTED_REPORTED = False
_MISSING_REPORTED = False
_GRID_REPORTED = False


def settings() -> dict:
    from .fast import config
    return {**DEFAULTS, **(config().get("vision") or {})}


def needed(snap: Snapshot) -> bool:
    """A window with almost nothing to choose from in its accessibility tree."""
    named = [e for e in snap.elements if e.kind != "menu" and e.label and not e.seen]
    return len(named) < settings()["min_elements"]


def elements_from_text(found: list[tuple[str, list[float]]], frame: list[float], known: set[str], first_id: int,
                       limit: int) -> list[Element]:
    """Elements for what was read, placed on the screen. Text the accessibility tree already
    names is left out (it has a real element), and so is the same text at the same place."""
    out: list[Element] = []
    taken: set = set()
    for text, (x, y, w, h) in found:
        label = text.strip()[:80]
        key = (L.fold(label), round(x, 2), round(y, 2))
        if not label or L.fold(label) in known or key in taken or w <= 0 or h <= 0:
            continue
        taken.add(key)
        place = [round(frame[0] + x * frame[2], 1), round(frame[1] + y * frame[3], 1), round(w * frame[2], 1), round(h * frame[3], 1)]
        out.append(Element(id=first_id + len(out), role="AXStaticText", kind="link", label=label, frame=place, seen=True))
        if len(out) >= limit:
            break
    return out


def augment(snap: Snapshot, grab=grab, read=read_text, allowed=available) -> int:
    """Add what can be read in the front window to the snapshot. Returns how many elements were
    added (0 when the screen may not be looked at, the window is private or sensitive, or there
    is no window)."""
    pid = (snap.app or {}).get("pid")
    if not pid or snap.stats.get("vision") is not None or not allowed():
        return 0
    if ocrprivacy.has_sensitive_snapshot(snap):
        snap.stats["vision"] = {"added": 0, "ms": 0.0}
        return 0
    configuration = settings()
    t0 = time.perf_counter()
    image, frame = grab(pid)
    if image is None:
        snap.stats["vision"] = {"added": 0, "ms": 0.0}
        return 0
    if not allowed():
        return 0
    found = read(image, configuration["languages"], configuration["min_confidence"],
                 configuration["max_words_per_line"])
    if not allowed():
        return 0
    if ocrprivacy.has_sensitive_reading(found, snap):
        snap.stats["vision"] = {"added": 0, "ms": round((time.perf_counter() - t0) * 1e3, 1)}
        return 0
    known = {L.fold(e.label) for e in snap.elements if e.label and e.kind != "menu"}
    new = elements_from_text(found, frame, known, len(snap.elements) + 1, configuration["max_elements"])
    snap.add(new)
    snap.stats["vision"] = {"added": len(new), "ms": round((time.perf_counter() - t0) * 1e3, 1)}
    return len(new)


# ---------------------------------------------------------------- pointing at what has no name
def to_screen(point: tuple[float, float], seen_size: tuple[float, float], frame: list[float]) -> tuple[float, float]:
    """A point in the image as the model saw it (it works on a resized copy) -> screen points."""
    return frame[0] + point[0] / seen_size[0] * frame[2], frame[1] + point[1] / seen_size[1] * frame[3]


def _pointing_dependencies_present(find_spec=importlib.util.find_spec) -> bool:
    """Whether the local pointer model can run: a torch model through transformers, whose processor
    loads a video processor from torchvision even for a picture on its own."""
    modules = ("torch", "transformers", "torchvision")
    return all(find_spec(module) is not None for module in modules)


def _report_pointing_unavailable() -> None:
    """Say once, on the error stream, why pointing at an icon does nothing on this Mac."""
    global _UNAVAILABLE_REPORTED
    if _UNAVAILABLE_REPORTED:
        return
    _UNAVAILABLE_REPORTED = True
    print("vision: pointing at an icon needs torch, transformers and torchvision, which are not "
          "installed; the window's text is still read by the system", file=sys.stderr)


def _report_pointing_disabled() -> None:
    """Say once, on the error stream, that this Mac's memory keeps the pointer model off."""
    global _DISABLED_REPORTED
    if _DISABLED_REPORTED:
        return
    _DISABLED_REPORTED = True
    print("vision: this Mac's memory keeps the local pointer model off (runtime/capacity.py); "
          "the window's text is still read by the system", file=sys.stderr)


def _report_pointer_substituted(name: str) -> None:
    """Say once, on the error stream, that the configured pointer is not here and Holo is."""
    global _SUBSTITUTED_REPORTED
    if _SUBSTITUTED_REPORTED:
        return
    _SUBSTITUTED_REPORTED = True
    print(f"vision: {name} is not on this Mac; pointing with {HOLO_MODEL}, which is", file=sys.stderr)


def _report_pointer_missing(name: str) -> None:
    """Say once, on the error stream, that neither the configured pointer nor Holo is here."""
    global _MISSING_REPORTED
    if _MISSING_REPORTED:
        return
    _MISSING_REPORTED = True
    print(f"vision: neither {name} nor {HOLO_MODEL} is on this Mac; pointing at an icon is "
          "unavailable until tools/scripts/setup_models.sh fetches the configured one",
          file=sys.stderr)


def _pointer_on_this_mac(name: str) -> dict | None:
    """The pointer model loaded from this Mac, None when it is not here or will not load."""
    try:
        return _load_pointer(name)
    except (OSError, ValueError):
        return None


def _pointer_for(name: str) -> dict | None:
    """The pointer model to load: the configured one when it is on this Mac, else Holo when it is,
    else None with one line. Nothing is downloaded here; setup_models.sh fetches the configured one."""
    loaded = _pointer_on_this_mac(name)
    if loaded is not None:
        return loaded
    if name == HOLO_MODEL:
        _report_pointer_missing(name)
        return None
    loaded = _pointer_on_this_mac(HOLO_MODEL)
    if loaded is None:
        _report_pointer_missing(name)
        return None
    _report_pointer_substituted(name)
    return loaded


def _load_pointer(name: str) -> dict:
    """The pointer model, its processor and torch, loaded from this Mac through transformers.

    Both loads are local only: a model that is not here is never fetched over the network.
    """
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    dtype = torch.float16 if device == "mps" else torch.float32
    processor = AutoProcessor.from_pretrained(name, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(name, dtype=dtype, local_files_only=True).to(device).eval()
    return {"name": name, "processor": processor, "model": model, "device": device, "torch": torch}


def _ask_without_thinking(processor) -> dict[str, bool]:
    """`enable_thinking` off, for the models whose chat template reads the flag.

    transformers hands an argument its model's template does not read to the processor's own call,
    and warns about it on every call: only the models that read the flag are told.
    """
    template = processor.chat_template
    if isinstance(template, dict):
        template = template.get("default")
    if "enable_thinking" not in (template or ""):
        return {}
    return {"enable_thinking": False}


def pointer_profile(model_id: str) -> tuple[str, tuple[float, float]]:
    """The question template and answer grid a pointer model was measured with (data/fast.yaml).

    A model with no entry there is asked the way Holo is, with the question and grid kept here
    when the map has no entry for Holo either.
    """
    pointers = settings().get("pointers") or {}
    chosen = pointers.get(model_id)
    if chosen is None:
        chosen = pointers.get(HOLO_MODEL, HOLO_PROFILE)
    return chosen["prompt"], _answer_grid(chosen.get("grid"))


def _answer_grid(configured) -> tuple[float, float]:
    """The grid a model's answer is on: two finite positive numbers, else 1000 by 1000, said once."""
    if _is_grid(configured):
        return float(configured[0]), float(configured[1])

    _report_grid_ignored(configured)
    return DEFAULT_GRID


def _is_grid(configured) -> bool:
    """Whether this is two finite positive numbers, for the width and the height."""
    if not isinstance(configured, (list, tuple)) or len(configured) != 2:
        return False
    return all(_is_number(size) and math.isfinite(size) and size > 0 for size in configured)


def _report_grid_ignored(configured) -> None:
    """Say once, on the error stream, that the configured grid cannot be read on."""
    global _GRID_REPORTED
    if _GRID_REPORTED:
        return
    _GRID_REPORTED = True
    print(f"vision: the grid {configured!r} is not two positive numbers; answers are read on "
          f"{DEFAULT_GRID[0]:g} by {DEFAULT_GRID[1]:g}", file=sys.stderr)


def _fit_to_side(picture, side: int):
    """The picture with its longest side at most `side`, proportions kept; a smaller one as it is."""
    width, height = picture.size
    longest = max(width, height)
    if longest <= side:
        return picture
    scale = side / longest
    return picture.resize((max(1, round(width * scale)), max(1, round(height * scale))))


def locate(image, target: str, policy: capacity.Settings | None = None, *,
           measurement: Measurement | None = None) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """((x, y), (width, height)): where the model points for `target`, on the grid its answer is
    on. The model named by `pointer_model` is asked with its own question (data/fast.yaml) and
    loaded again when the setting changes. None when torch, transformers or torchvision is
    missing: pointing at an icon is the only thing this needs them for, and the first time it
    cannot run a single line says so (the text in the window is still read by the system's own
    recogniser, which needs none of them). Nothing is downloaded here either: a pointer model that
    is not on this Mac is not pointed with, or Holo is, when Holo is the one that is here. None,
    too, when this Mac's memory keeps the optional model off (runtime/capacity.py).

    Args:
        image: the window as the model sees it.
        target: the thing to point at, in the user's words.
        policy: the memory settings, resolved on first use by default.
        measurement: the command's optional usage recorder.
    """
    if not (policy or capacity.settings()).pointer:
        _report_pointing_disabled()
        return None

    if not _pointing_dependencies_present():
        _report_pointing_unavailable()
        return None

    with _POINTER_LOCK:
        return _locate_with_pointer(image, target, measurement)


def _locate_with_pointer(image, target: str, measurement: Measurement | None) -> tuple[
    tuple[float, float], tuple[float, float]
] | None:
    configuration = settings()
    name = configuration["pointer_model"]
    if _POINTER.get("requested") != name:
        _POINTER.clear()
        loaded = _pointer_for(name)
        if loaded is None:
            return None
        _POINTER.update(loaded)
        _POINTER["requested"] = name
    processor, model, device, torch = (_POINTER["processor"], _POINTER["model"], _POINTER["device"],
                                       _POINTER["torch"])
    template, grid = pointer_profile(_POINTER["name"])

    picture = _fit_to_side(image, int(configuration["pointer_side"]))
    # Replaced, not formatted: the JSON family's prompt carries braces of its own.
    question = template.replace("{target}", target)
    messages = [{"role": "user", "content": [{"type": "image", "image": picture}, {"type": "text", "text": question}]}]
    inputs = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True,
                                           return_tensors="pt", **_ask_without_thinking(processor)).to(device)
    prompt_length = inputs["input_ids"].shape[1]
    call = PointerCall(_POINTER["name"], time.perf_counter(), prompt_length) if measurement is not None else None
    tokens = None
    try:
        with torch.no_grad():
            generated_ids = model.generate(**inputs, max_new_tokens=32, do_sample=False)
        tokens = generated_ids[0][prompt_length:]
    finally:
        if measurement is not None and call is not None:
            measurement.model(call.event(len(tokens) if tokens is not None else None))
    answer = processor.decode(tokens, skip_special_tokens=True)
    point = parse_point(answer, grid)
    if point is None:
        return None
    return point, grid


def nameless_control_at(reader, pid: int, x: float, y: float) -> bool:
    """Whether what the accessibility tree has at this point is something pressable without a
    name: the only kind of thing a point from the vision model is trusted for."""
    try:
        import ApplicationServices as AS
        err, el = AS.AXUIElementCopyElementAtPosition(reader.ax.app_element(pid), float(x), float(y), None)
        if err != 0 or el is None:
            return False
        raw = reader.ax.attrs(el, ["AXRole", "AXTitle", "AXDescription", "AXHelp", "AXValue"]) or {}
    except Exception:  # noqa: BLE001
        return False
    named = any(str(raw.get(k) or "").strip() for k in ("AXTitle", "AXDescription", "AXHelp"))
    return raw.get("AXRole") in PRESSABLE_ROLES and not named


def point_at(snap: Snapshot, reader, request: str, grab=grab, locate=locate, nameless=nameless_control_at, allowed=available) -> Element | None:
    """An element for what the request names, found by looking at the window: None when looking is
    off or not allowed, when the model gives no point, or when the point is not on a nameless
    control (and the window is not one that describes almost nothing)."""
    configuration = settings()
    pid = (snap.app or {}).get("pid")
    if not configuration.get("pointing") or not pid or not request.strip() or not allowed():
        return None
    if any(groundboard.square_of(word) is not None for word in re.findall(r"\w+", request)):
        return None

    image, frame = grab(pid)
    if image is None or not ground.is_frame(frame):
        return None
    picture = to_pil(image) if not hasattr(image, "size") else image
    if hasattr(picture, "resize"):
        # At the size of the window in points, not in pixels: on a Retina screen the full
        # picture took 8 s and the model was right on 4 of 12 real toolbar buttons; at point
        # size, 1.7 s and 8 of 12 (browser toolbar, both languages).
        picture = picture.resize((max(1, int(frame[2])), max(1, int(frame[3]))))
    found = locate(picture, request.strip())
    if not isinstance(found, (tuple, list)) or len(found) != 2:
        return None
    point, grid = found
    if not ground.is_point(point) or not ground.is_point(grid) or min(grid) <= 0:
        return None
    located = ground.screen(frame, to_screen(point, grid, frame))
    if located.point is None or ground.anchors(snap, located.point):
        return None
    x, y = located.point
    if not (needed(snap) or nameless(reader, pid, x, y)):
        return None
    return Element(id=len(snap.elements) + 1, role="AXButton", kind="button", label=request.strip()[:80],
                   frame=[round(x - 12, 1), round(y - 12, 1), 24.0, 24.0], seen=True)
