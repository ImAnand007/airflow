from collections.abc import Callable
from types import ModuleType

from .. import keys


def platform() -> ModuleType:
    """Load event APIs before installing a watcher."""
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
