from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FORBIDDEN_MODULES = (
    "runtime.axtree",
    "runtime.host.mac",
    "runtime.server",
    "action.trigger",
    "desktop.application",
    "desktop.overlay",
    "AppKit",
    "Quartz",
    "mlx",
)
_IMPORT_CHECK = f"""
import sys
from runtime.snapshot import Element, Snapshot

element = Element(id=1, role="AXButton", kind="button", label="Save")
snapshot = Snapshot(app=dict(name="Notes"), elements=[element])
assert snapshot.get(1) is element
assert element.line() == '#1 button "Save"'
assert snapshot.serialize().splitlines() == ['app "Notes"', '#1 button "Save"']
leaked = [name for name in {FORBIDDEN_MODULES!r} if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


def test_importing_snapshot_and_using_it_loads_no_os_model_server_or_ui_module() -> None:
    """A fresh interpreter builds and serializes a snapshot without the platform or app layers."""
    result = subprocess.run([sys.executable, "-c", _IMPORT_CHECK], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()
