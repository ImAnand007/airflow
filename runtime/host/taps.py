from collections.abc import Callable
from types import ModuleType
from typing import Protocol

from .. import keys


class PlatformAccess(Protocol):
    def is_denied(self) -> bool:
        """Whether event platform access is denied."""


_platform_access: PlatformAccess | None = None


def use_platform_access(platform_access: PlatformAccess) -> None:
    """Install a one-way event platform gate; once installed it cannot be replaced."""
    global _platform_access
    if _platform_access is None:
        _platform_access = platform_access


def is_platform_access_denied() -> bool:
    """Whether the installed event platform gate denies access."""
    return _platform_access is not None and _platform_access.is_denied()


def platform() -> ModuleType:
    """Load event APIs before installing a watcher."""
    if is_platform_access_denied():
        raise PermissionError("event platform access is denied")

    import Quartz

    keys.warm()
    return Quartz


def listen(quartz: ModuleType, tap: object, ready: Callable[[Callable[[], bool]], bool]) -> None:
    """Run a listen-only tap after verifying that it was enabled."""
    if tap is None:
        return

    def enable() -> bool:
        quartz.CGEventTapEnable(tap, True)
        return bool(quartz.CGEventTapIsEnabled(tap))

    source = quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
    if source is None:
        return

    quartz.CFRunLoopAddSource(quartz.CFRunLoopGetCurrent(), source, quartz.kCFRunLoopCommonModes)
    if ready(enable):
        quartz.CFRunLoopRun()
