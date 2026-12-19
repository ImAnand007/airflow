"""Reading windows with the eyes: local OCR and a local pointer model, nothing leaves the Mac."""
from __future__ import annotations

import re
import threading
import time

from . import capacity, pointermodel
from . import ground, groundboard, lang as L, localcapture, nameless as nameless_lookup, ocrprivacy, pointerimage
from .snapshot import Element, Snapshot
from .coordinates import DEFAULT_GRID as DEFAULT_GRID, parse_point
from .host.recognition import (available, focused_frame as focused_frame, grab, read_text,
                               the_focused as the_focused, to_pil as to_pil,
                               window_numbered as window_numbered, window_of as window_of)
from .measurement import Measurement
from .measurement.local import PointerCall

_DEFAULT_GRAB = grab
_pointing_dependencies_present = pointermodel.dependencies_present
_load_pointer = pointermodel.load_pointer
_BOX_TOLERANCE = 1e-9
DEFAULTS = {"min_elements": 6, "max_elements": 120, "max_words_per_line": 8, "min_confidence": 0.4,
            "languages": ["es-ES", "en-US"], "pointing": True, "pointer_model": "inclusionAI/UI-Venus-1.5-2B",
            # On the same 179 named controls UI-Venus was right 101 times at 768 px, 126 at 896 and
            # 135 at 1024, a median answer taking 995, 1248 and 1509 ms: lowering it costs clicks.
            "pointer_side": 1024}
HOLO_MODEL = pointermodel.HOLO_MODEL
HOLO_PROFILE = pointermodel.HOLO_PROFILE
# Roles a nameless thing under the pointer may have for it to count as "an icon one can press".
PRESSABLE_ROLES = nameless_lookup.PRESSABLE_ROLES
nameless_control_at = nameless_lookup.nameless_control_at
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
    if limit <= 0 or not ground.is_frame(frame):
        return []

    out: list[Element] = []
    taken: set = set()
    for text, raw in found:
        if not ground.is_frame(raw):
            continue
        x, y, w, h = (float(value) for value in raw)
        if x < -_BOX_TOLERANCE or y < -_BOX_TOLERANCE or x + w > 1 + _BOX_TOLERANCE or y + h > 1 + _BOX_TOLERANCE:
            continue
        x, y, w, h = max(x, 0.0), max(y, 0.0), min(x + w, 1.0) - max(x, 0.0), min(y + h, 1.0) - max(y, 0.0)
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


def augment(snap: Snapshot, grab=_DEFAULT_GRAB, read=read_text, allowed=available, reader=None) -> int:
    """Add what can be read in the front window to the snapshot. Returns how many elements were
    added (0 when the screen may not be looked at, the window is private or sensitive, or there
    is no window)."""
    pid = localcapture.snapshot_pid(snap)
    if not pid or snap.stats.get("vision") is not None or not allowed():
        return 0
    if snap.scope or snap.context_menu or ocrprivacy.has_sensitive_snapshot(snap):
        snap.stats["vision"] = {"added": 0, "ms": 0.0}
        return 0
    configuration = settings()
    t0 = time.perf_counter()
    local = None
    if grab is _DEFAULT_GRAB:
        local = localcapture.capture(snap, reader)
        if local is None:
            snap.stats["vision"] = {"added": 0, "ms": 0.0}
            return 0
        image, frame = local.image, local.frame
    else:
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
    if local is not None and not localcapture.is_current(local, snap, reader):
        snap.stats["vision"] = {"added": 0, "ms": round((time.perf_counter() - t0) * 1e3, 1)}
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


def _report_pointing_unavailable() -> None:
    global _UNAVAILABLE_REPORTED
    if not _UNAVAILABLE_REPORTED:
        _UNAVAILABLE_REPORTED = True
        pointermodel.report_unavailable()


def _report_pointing_disabled() -> None:
    global _DISABLED_REPORTED
    if not _DISABLED_REPORTED:
        _DISABLED_REPORTED = True
        pointermodel.report_disabled()


def _report_pointer_substituted(name: str) -> None:
    global _SUBSTITUTED_REPORTED
    if not _SUBSTITUTED_REPORTED:
        _SUBSTITUTED_REPORTED = True
        pointermodel.report_substituted(name)


def _report_pointer_missing(name: str) -> None:
    global _MISSING_REPORTED
    if not _MISSING_REPORTED:
        _MISSING_REPORTED = True
        pointermodel.report_missing(name)


def _pointer_for(name: str) -> dict | None:
    """The pointer model to load: the configured one when it is on this Mac, else Holo when it is,
    else None with one line. Nothing is downloaded here; setup_models.sh fetches the configured one."""
    selection = pointermodel.pointer_for(name, _load_pointer)
    if selection.is_missing:
        _report_pointer_missing(name)
    elif selection.is_substituted:
        _report_pointer_substituted(name)

    return selection.model


def pointer_profile(model_id: str) -> tuple[str, tuple[float, float]]:
    """The question template and answer grid a pointer model was measured with."""
    return pointermodel.pointer_profile(model_id, settings(), _report_grid_ignored)


def _report_grid_ignored(configured) -> None:
    global _GRID_REPORTED
    if not _GRID_REPORTED:
        _GRID_REPORTED = True
        pointermodel.report_grid_ignored(configured)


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
    if not pointermodel.pointing_enabled(policy, _report_pointing_disabled):
        return None

    if not _pointing_dependencies_present():
        _report_pointing_unavailable()
        return None

    with _POINTER_LOCK:
        return _locate_with_pointer(image, target, measurement)


def _locate_with_pointer(image, target: str, measurement: Measurement | None) -> tuple[
    tuple[float, float], tuple[float, float]] | None:
    configuration = settings()
    name = configuration["pointer_model"]
    if _POINTER.get("requested") != name:
        _POINTER.clear()
        loaded = _pointer_for(name)
        if loaded is None:
            return None
        _POINTER.update(loaded)
        _POINTER["requested"] = name
    processor, model, device, torch = (_POINTER["processor"], _POINTER["model"], _POINTER["device"], _POINTER["torch"])
    template, grid = pointer_profile(_POINTER["name"])

    picture = pointerimage.fit_to_side(image, int(configuration["pointer_side"]))
    # Replaced, not formatted: the JSON family's prompt carries braces of its own.
    question = template.replace("{target}", target)
    messages = [{"role": "user", "content": [{"type": "image", "image": picture}, {"type": "text", "text": question}]}]
    inputs = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True,
                                           return_tensors="pt",
                                           **pointermodel.ask_without_thinking(processor)).to(device)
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


def point_at(snap: Snapshot, reader, request: str, grab=_DEFAULT_GRAB, locate=locate,
             nameless=nameless_control_at, allowed=available, prepare=pointerimage.at_points) -> Element | None:
    """An element for what the request names, found by looking at the window: None when looking is
    off or not allowed, when the model gives no point, or when the point is not on a nameless
    control (and the window is not one that describes almost nothing)."""
    pid = localcapture.snapshot_pid(snap)
    if not pid or snap.scope or snap.context_menu or ocrprivacy.has_sensitive_snapshot(snap):
        return None
    configuration = settings()
    if not configuration.get("pointing") or not request.strip() or not allowed():
        return None
    if any(groundboard.square_of(word) is not None for word in re.findall(r"\w+", request)):
        return None

    local = None
    if grab is _DEFAULT_GRAB:
        local = localcapture.capture(snap, reader)
        if local is None:
            return None
        image, frame = local.image, local.frame
    else:
        image, frame = grab(pid)
    if image is None or not ground.is_frame(frame):
        return None
    if local is not None and not allowed():
        return None
    if prepare is pointerimage.at_points:
        side = int(configuration.get("pointer_side", DEFAULTS["pointer_side"]))
        picture = pointerimage.at_fitted_points(image, frame, side)
    else:
        picture = prepare(image, frame)
    if picture is None:
        return None
    found = locate(picture, request.strip())
    if not isinstance(found, (tuple, list)) or len(found) != 2:
        return None
    if not allowed():
        return None
    if local is not None and not localcapture.is_current(local, snap, reader):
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
    if not allowed():
        return None
    return Element(id=len(snap.elements) + 1, role="AXButton", kind="button", label=request.strip()[:80],
                   frame=[round(x - 12, 1), round(y - 12, 1), 24.0, 24.0], seen=True)
