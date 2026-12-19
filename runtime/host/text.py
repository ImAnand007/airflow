from __future__ import annotations

from typing import Any


def text_range(location: int, length: int) -> Any:
    """Create the platform accessibility value for a UTF-16 range of text."""
    import ApplicationServices as services
    from Foundation import NSRange

    return services.AXValueCreate(services.kAXValueCFRangeType, NSRange(location, length))
