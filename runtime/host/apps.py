from __future__ import annotations

import subprocess


class MacApps:
    """`Apps` over `runtime/apps.py` and the macOS launch services."""

    def index(self) -> dict[str, str]:
        from ..apps import index
        return index()

    def resolve(self, name: str, cutoff: float = 0.72, prefix: bool = True) -> tuple[str, str] | None:
        from ..apps import resolve
        return resolve(name, cutoff, prefix)

    def launch(self, path: str) -> bool:
        """`open -a`, the same call `runtime/executor.py` makes to start an app."""
        try:
            r = subprocess.run(["/usr/bin/open", "-a", path], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return r.returncode == 0

    def is_browser(self, path: str) -> bool:
        from ..apps import is_browser
        return is_browser(path)

    def default_browser(self) -> str | None:
        """The default browser's bundle path, or None when macOS cannot say."""
        try:
            from AppKit import NSWorkspace
            from Foundation import NSURL
            address = NSURL.URLWithString_("https://example.com")
            application = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(address)
            return str(application.path()) if application is not None else None
        except Exception:  # noqa: BLE001  no browser lookup is never fatal
            return None

    def default_for_path(self, path: str) -> str | None:
        """The app macOS opens this path with, or None when the system cannot say."""
        try:
            from AppKit import NSWorkspace
            from Foundation import NSURL
            application = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.fileURLWithPath_(path))
        except Exception:  # noqa: BLE001  a path the system does not answer for has no app
            return None

        return str(application.path()) if application is not None else None
