from __future__ import annotations

import sys
from collections.abc import Callable

SystemLanguages = Callable[[], list[str]]


def system_language_tags(platform_name: str | None = None,
                         windows_languages: SystemLanguages | None = None) -> list[str]:
    """The user's preferred system language tags, in order, from the platform.

    macOS reads `NSLocale`; Windows reads the user preferred UI languages; every other platform
    has no source and returns nothing.

    Args:
        platform_name: The platform to read, `sys.platform` when omitted.
        windows_languages: The Windows source, injected in tests; the real native call when omitted.

    Returns:
        The language tags in the user's order, or an empty list when the platform has no source.
    """
    platform = sys.platform if platform_name is None else platform_name
    if platform == "win32":
        return (windows_languages or _windows_language_tags)()
    if platform == "darwin":
        return macos_language_tags()
    return []


def macos_language_tags(read: SystemLanguages | None = None) -> list[str]:
    """The macOS user's preferred language tags, in order, from NSLocale.

    Args:
        read: The NSLocale reader, injected in tests; the real framework when omitted.

    Returns:
        The language tags in the user's order, or an empty list when the framework is unavailable.
    """
    try:
        return (read or _read_ns_locale_languages)()
    except Exception:
        return []


def _windows_language_tags() -> list[str]:
    from runtime.host.windows import locale

    return locale.user_preferred_languages()


def _read_ns_locale_languages() -> list[str]:
    from Foundation import NSLocale

    return [str(tag) for tag in NSLocale.preferredLanguages()]
