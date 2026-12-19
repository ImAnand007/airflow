from __future__ import annotations

from vendor.opendive.mac import tree as T

from .windows import Placement


class MacWindows:
    """The real Mac: accessibility reads and sets the window, AppKit knows the screens."""

    def __init__(self, reader, screens=None, application_services=None):
        self.reader = reader
        self.screens = screens or _appkit_screens
        self.application_services = application_services or _application_services

    def front_window(self) -> object | None:
        """The front app's focused window, or None when there is none to move."""
        try:
            pid = (self.reader.front() or {}).get("pid")
            if not pid:
                return None
            app = self.reader.ax.app_element(int(pid))
            return self.reader.ax.attr_raw(app, "AXFocusedWindow") or self.reader.ax.attr_raw(app, "AXMainWindow")
        except Exception:  # noqa: BLE001  no window can be read means nothing can be moved
            return None

    def frame(self, window) -> tuple[float, float, float, float] | None:
        """The window's (x, y, width, height), or None when it does not say."""
        try:
            raw = self.reader.ax.attrs(window, ["AXPosition", "AXSize"]) or {}
        except Exception:  # noqa: BLE001
            return None
        found = T.frame_of(raw)
        return tuple(float(value) for value in found) if found else None

    def visible_frame(self, window) -> tuple[float, float, float, float] | None:
        """The visible part of the screen the window is on, in accessibility's coordinates.

        AppKit puts a screen's origin at the bottom left with Y growing up; accessibility puts the
        origin at the top left of the primary screen with Y growing down. The primary screen's
        height is what turns one into the other: a point's accessible Y is that height minus its
        AppKit Y, and a rectangle keeps its top edge by subtracting its bottom edge.
        """
        found = self.frame(window)
        if found is None:
            return None
        try:
            screens = list(self.screens() or [])
        except Exception:  # noqa: BLE001  without AppKit the geometry cannot be known
            return None
        if not screens:
            return None
        primary_height = float(screens[0].frame().size.height)
        centre_x, centre_y = found[0] + found[2] / 2.0, found[1] + found[3] / 2.0
        appkit_y = primary_height - centre_y
        for screen in screens:
            full, visible = screen.frame(), screen.visibleFrame()
            inside_x = full.origin.x <= centre_x <= full.origin.x + full.size.width
            inside_y = full.origin.y <= appkit_y <= full.origin.y + full.size.height
            if inside_x and inside_y:
                return (float(visible.origin.x), primary_height - float(visible.origin.y + visible.size.height),
                        float(visible.size.width), float(visible.size.height))
        return None

    def move(self, window, placement: Placement, original: tuple[float, float, float, float]) -> bool:
        """Put the window where `placement` says, leaving it as it was when a step is refused.

        The position is written first, then the size. A window that then refuses the size is put
        back where it was, so a refused move never leaves it half moved; `center` keeps the size
        and writes only the position.
        """
        try:
            services = self.application_services()
        except Exception:  # noqa: BLE001  without ApplicationServices nothing can be written
            return False
        if not self._write(window, "AXPosition", _point_value(services, placement.x, placement.y)):
            return False
        if placement.keeps_size:
            return True
        if self._write(window, "AXSize", _size_value(services, placement.width, placement.height)):
            return True
        self._write(window, "AXPosition", _point_value(services, original[0], original[1]))
        return False

    def _write(self, window, attribute: str, value) -> bool:
        """Hand one accessibility attribute to the window; False when there is nothing to hand."""
        if value is None:
            return False
        return self.reader.ax.set_attr(window, attribute, value) == 0


def _appkit_screens() -> list:
    """The Mac's screens, in AppKit's coordinates. Imported here, so a test that passes its own
    screens never loads AppKit."""
    from AppKit import NSScreen
    return list(NSScreen.screens() or [])


def _application_services():
    """ApplicationServices, imported here, so a test that passes its own never loads it."""
    import ApplicationServices
    return ApplicationServices


def _point_value(services, x: float, y: float):
    """An accessibility value for a point, made by whichever ApplicationServices was given."""
    return services.AXValueCreate(services.kAXValueCGPointType, (float(x), float(y)))


def _size_value(services, width: float, height: float):
    """An accessibility value for a size, made by whichever ApplicationServices was given."""
    return services.AXValueCreate(services.kAXValueCGSizeType, (float(width), float(height)))