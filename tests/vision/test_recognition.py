"""The macOS capture and OCR adapter stays lazy and keeps runtime.vision's public API."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
MOVED_API = ("available", "window_of", "the_focused", "focused_frame", "window_numbered", "grab",
             "read_text", "to_pil")
FORBIDDEN = ("AppKit", "Quartz", "ApplicationServices", "Foundation", "objc", "Vision", "PIL",
             "torch", "transformers")
_IMPORT_CHECK = """
import importlib, sys
for module in {modules!r}:
    importlib.import_module(module)
leaked = [name for name in {forbidden!r} if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


@pytest.mark.parametrize("modules", (
    ("runtime.host.recognition", "runtime.vision"),
    ("runtime.vision", "runtime.host.recognition"),
))
def test_importing_recognition_and_vision_loads_no_native_framework(modules):
    result = subprocess.run(
        [sys.executable, "-c", _IMPORT_CHECK.format(modules=modules, forbidden=FORBIDDEN)],
        cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, f"importing loads {result.stdout.strip() or result.stderr.strip()}"


def test_vision_keeps_the_capture_and_ocr_api_moved_to_recognition():
    from runtime import vision
    from runtime.host import recognition

    mismatched = [name for name in MOVED_API if getattr(vision, name) is not getattr(recognition, name)]

    assert mismatched == []
