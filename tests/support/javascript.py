import json
import shutil
import subprocess
from pathlib import Path

SYSTEM_ENGINE = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
TIMEOUT_IN_SECONDS = 120


def find_engine() -> str | None:
    """A program that runs plain JavaScript without a window, or None where there is none."""
    return shutil.which("node") or shutil.which(SYSTEM_ENGINE)


def run_javascript(engine: str, source: str, folder: Path) -> object:
    """Run a script and read the one JSON value it prints.

    Args:
        engine: What find_engine returned.
        source: The whole script.
        folder: Where the script can be written.

    Returns:
        The decoded value.
    """
    script = folder / "script.js"
    script.write_text(source, encoding="utf-8")
    completed = subprocess.run([engine, str(script)], capture_output=True, text=True, encoding="utf-8",
                               timeout=TIMEOUT_IN_SECONDS, check=False)
    assert completed.returncode == 0, completed.stderr[-2000:] or completed.stdout[-2000:]

    return json.loads(completed.stdout)
