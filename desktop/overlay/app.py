"""The visual layer itself: one borderless, click-through window per display, showing what
Freefall hears and about to touch.

Runs as its own process (`python -m desktop.overlay.app`) because AppKit wants the main thread and
the runtime's main thread is busy with audio. The runtime writes JSON lines to our stdin
(see `desktop/overlay/protocol.py`); a reader thread forwards each one to the main thread, and end
of input or `Quit` ends the process.

There is a window for every screen because element frames are global points: a ring belongs
in the window of the display that holds it, while the status pill and the confirmation stay
on the main (primary) display. All of the decisions, which display a ring belongs to, when
an idle transcript clears, when the last ring expires, live in `protocol.ViewState`, so
this file only paints it with plain AppKit calls.

It must never get in the way: the windows take no focus (`canBecomeKeyWindow` is False and
they are ordered front without activating), ignore the mouse, float above normal windows on
every Space, including over full-screen apps, and have `sharingType` none so screen
capture, and therefore whatever the user shares, does not contain them.
"""
from __future__ import annotations

import math
import sys
import threading
import time
from collections.abc import Callable

import objc
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSInsetRect,
    NSMakePoint,
    NSMakeRect,
    NSScreen,
    NSStatusWindowLevel,
    NSTimer,
    NSView,
    NSWindow,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSWindowCollectionBehaviorStationary,
    NSWindowSharingNone,
    NSWindowStyleMaskBorderless,
)
from Foundation import NSString
from PyObjCTools import AppHelper

from .protocol import ANSWER_LINES, AnyMessage, Quit, ViewState, parse, wrap_lines

PILL_BOTTOM = 64.0          # points above the bottom of the screen
PILL_HEIGHT = 30.0
CONFIRM_HEIGHT = 44.0
MAX_TRANSCRIPT = 80         # the last characters of what is being said, no more
MAX_LABEL = 60
ANSWER_FONT = 14.0
ANSWER_LINE_H = 18.0
ANSWER_PAD = 12.0
ANSWER_GAP = 10.0           # between the answer panel and whatever sits above it
ANSWER_MAX_WIDTH = 420.0    # the answer panel never grows wider than this
FADE_S = 0.25               # the ring fades over the last quarter second of its life
TICK_S = 0.05               # 20 frames a second: enough for a fade and a countdown

STATE_RGB = {
    "idle": (0.55, 0.55, 0.58),
    "listening": (0.20, 0.62, 1.00),
    "thinking": (1.00, 0.62, 0.15),
    "acting": (0.20, 0.80, 0.40),
}
PANEL_RGB = (0.07, 0.07, 0.08)
CONFIRM_RGB = (1.00, 0.58, 0.15)


def _rgba(rgb: tuple[float, float, float], alpha: float) -> NSColor:
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(rgb[0], rgb[1], rgb[2], alpha)


def _attrs(size: float, alpha: float = 1.0, bold: bool = False) -> dict:
    font = NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size)
    return {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha),
    }


def _text_size(text: str, attrs: dict):
    return NSString.stringWithString_(text).sizeWithAttributes_(attrs)


def _panel(rect, radius: float, alpha: float) -> NSBezierPath:
    """A dark rounded panel, returned so the caller can clip its text into it."""
    path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius)
    _rgba(PANEL_RGB, alpha).set()
    path.fill()
    return path


def _draw_text(text: str, x: float, y: float, attrs: dict) -> None:
    NSString.stringWithString_(text).drawAtPoint_withAttributes_(NSMakePoint(x, y), attrs)


class OverlayView(NSView):
    """Paints one display's `ViewState` in a single AppKit pass."""

    def initWithFrame_(self, frame):
        self = objc.super(OverlayView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._model: ViewState | None = None
        return self

    def isOpaque(self) -> bool:
        return False

    # ------------------------------------------------------------- messages
    def apply_message(self, msg: AnyMessage) -> None:
        """Take one message. Main thread only: the reader thread posts it with callAfter."""
        model = self._model
        if model is None:
            return
        if model.apply(msg, time.monotonic()):
            self.setNeedsDisplay_(True)

    def tick_(self, timer) -> None:
        """Retire what expired; the state says whether another frame is still needed."""
        model = self._model
        if model is None:
            return
        if model.tick(time.monotonic()):
            self.setNeedsDisplay_(True)

    # -------------------------------------------------------------- drawing
    def drawRect_(self, rect) -> None:
        answer = self._answer_layout()
        self._draw_pill()
        self._draw_ring()
        self._draw_answer(answer)
        self._draw_confirm(answer)

    def _draw_pill(self) -> None:
        model = self._model
        if model is None or not model.is_main:
            return
        width = self.bounds().size.width
        text = model.text[-MAX_TRANSCRIPT:]
        attrs = _attrs(13.0)
        text_width = _text_size(text, attrs).width if text else 0.0
        pill_width = min(max(46.0, text_width + 44.0), max(120.0, width - 120.0))
        x = (width - pill_width) / 2.0
        pill = _panel(NSMakeRect(x, PILL_BOTTOM, pill_width, PILL_HEIGHT), PILL_HEIGHT / 2.0, 0.78)
        dot = NSMakeRect(x + 10.0, PILL_BOTTOM + PILL_HEIGHT / 2.0 - 5.0, 10.0, 10.0)
        _rgba(STATE_RGB.get(model.value, STATE_RGB["idle"]), 1.0).set()
        NSBezierPath.bezierPathWithOvalInRect_(dot).fill()
        if text:
            size = _text_size(text, attrs)
            NSGraphicsContext.saveGraphicsState()
            pill.addClip()
            _draw_text(text, x + 28.0, PILL_BOTTOM + (PILL_HEIGHT - size.height) / 2.0, attrs)
            NSGraphicsContext.restoreGraphicsState()

    def _draw_ring(self) -> None:
        model = self._model
        if model is None or model.ring is None:
            return
        frame, label, deadline = model.ring
        left = deadline - time.monotonic()
        if left <= 0:
            return
        alpha = min(1.0, left / FADE_S)
        rect = NSInsetRect(NSMakeRect(frame[0], frame[1], frame[2], frame[3]), -5.0, -5.0)
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            rect, min(10.0, rect.size.height / 2.0), min(10.0, rect.size.height / 2.0))
        path.setLineWidth_(2.5)
        _rgba(STATE_RGB["acting"], alpha).set()
        path.stroke()
        label = label[:MAX_LABEL]
        if not label:
            return
        attrs = _attrs(12.0, alpha, bold=True)
        size = _text_size(label, attrs)
        screen_width, screen_height = self.bounds().size.width, self.bounds().size.height
        chip_width, chip_height = size.width + 14.0, size.height + 5.0
        # Above the ring, or below it when the ring is against the top edge of the screen.
        y = rect.origin.y + rect.size.height + 7.0
        if y + chip_height > screen_height:
            y = max(0.0, rect.origin.y - chip_height - 7.0)
        x = min(max(0.0, rect.origin.x), max(0.0, screen_width - chip_width))
        _panel(NSMakeRect(x, y, chip_width, chip_height), 4.0, 0.78 * alpha)
        _draw_text(label, x + 7.0, y + 2.5, attrs)

    def _answer_layout(self):
        """(lines, width, height) for the answer panel, or None when there is nothing to say.

        The parking of words into lines is `protocol.wrap_lines`; here only the font and the
        panel width are decided, so the drawing itself stays thin.
        """
        model = self._model
        if model is None or not model.is_main or model.answer is None:
            return None
        text, deadline = model.answer
        if deadline - time.monotonic() <= 0:         # retire a hair before the tick catches it
            return None
        attrs = _attrs(ANSWER_FONT)
        screen_width = self.bounds().size.width
        limit = max(160.0, min(ANSWER_MAX_WIDTH, screen_width - 120.0))
        char_width = _text_size("n", attrs).width or 7.0
        max_chars = max(10, int((limit - ANSWER_PAD * 2.0) / char_width))
        lines = wrap_lines(text, max_chars, ANSWER_LINES)
        if not lines:
            return None
        width = min(limit, max(_text_size(line, attrs).width for line in lines) + ANSWER_PAD * 2.0)
        height = ANSWER_PAD * 2.0 + ANSWER_LINE_H * len(lines)
        return lines, width, height

    def _draw_answer(self, answer) -> None:
        """Paint the spoken answer as a rounded panel above the pill, like the pill itself."""
        if answer is None:
            return
        lines, width, height = answer
        screen_width = self.bounds().size.width
        x = (screen_width - width) / 2.0
        y = PILL_BOTTOM + PILL_HEIGHT + 16.0
        attrs = _attrs(ANSWER_FONT)
        panel = _panel(NSMakeRect(x, y, width, height), 12.0, 0.82)
        NSGraphicsContext.saveGraphicsState()
        panel.addClip()
        for index, line in enumerate(lines):
            top = y + height - ANSWER_PAD - (index + 1) * ANSWER_LINE_H
            _draw_text(line, x + ANSWER_PAD, top + (ANSWER_LINE_H - _text_size(line, attrs).height) / 2.0, attrs)
        NSGraphicsContext.restoreGraphicsState()

    def _draw_confirm(self, answer) -> None:
        model = self._model
        if model is None or not model.is_main or model.confirm is None:
            return
        question, deadline = model.confirm
        left = deadline - time.monotonic()
        if left <= 0:
            return
        seconds = str(max(1, math.ceil(left)))
        attrs, count_attrs = _attrs(14.0, bold=True), _attrs(15.0, bold=True)
        question_size = _text_size(question, attrs)
        count_size = _text_size(seconds, count_attrs)
        screen_width = self.bounds().size.width
        width = min(question_size.width + 100.0, max(200.0, screen_width - 120.0))
        x = (screen_width - width) / 2.0
        y = PILL_BOTTOM + PILL_HEIGHT + 16.0 + (answer[2] + ANSWER_GAP if answer else 0.0)
        rect = NSMakeRect(x, y, width, CONFIRM_HEIGHT)
        border = _panel(rect, 12.0, 0.86)
        border.setLineWidth_(2.0)
        _rgba(CONFIRM_RGB, 1.0).set()
        border.stroke()
        NSGraphicsContext.saveGraphicsState()
        border.addClip()
        _draw_text(question, x + 16.0, y + (CONFIRM_HEIGHT - question_size.height) / 2.0, attrs)
        _draw_text(seconds, x + width - count_size.width - 16.0,
                   y + (CONFIRM_HEIGHT - count_size.height) / 2.0, count_attrs)
        NSGraphicsContext.restoreGraphicsState()


class OverlayWindow(NSWindow):
    """A window that can never become key or main, so showing it cannot take focus."""

    def canBecomeKeyWindow(self) -> bool:
        return False

    def canBecomeMainWindow(self) -> bool:
        return False


def _screen_frames(screens) -> list[tuple[float, float, float, float]]:
    """Each display's global AppKit frame as a plain tuple: (x, y, width, height)."""
    frames = []
    for screen in screens:
        rect = screen.frame()
        frames.append((rect.origin.x, rect.origin.y, rect.size.width, rect.size.height))
    return frames


def _main_index(frames: list[tuple[float, float, float, float]]) -> int:
    """The display at AppKit (0, 0): the origin AX global coordinates are measured from."""
    for index, frame in enumerate(frames):
        if frame[0] == 0.0 and frame[1] == 0.0:
            return index
    return 0


def _build_panel(screen, frames, main_height, index, main_index):
    """A click-through window filled by a view over one display; returns (window, view)."""
    rect = screen.frame()
    size = NSMakeRect(0.0, 0.0, rect.size.width, rect.size.height)
    view = OverlayView.alloc().initWithFrame_(size)
    view._model = ViewState(frames, main_height, index, main_index)

    window = OverlayWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        rect, NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
    window.setContentView_(view)
    window.setOpaque_(False)
    window.setBackgroundColor_(NSColor.clearColor())
    window.setHasShadow_(False)
    window.setIgnoresMouseEvents_(True)
    window.setLevel_(NSStatusWindowLevel)
    window.setSharingType_(NSWindowSharingNone)
    window.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary
        | NSWindowCollectionBehaviorFullScreenAuxiliary | NSWindowCollectionBehaviorIgnoresCycle)
    window.setHidesOnDeactivate_(False)
    window.setReleasedWhenClosed_(False)
    window.orderFrontRegardless()           # visible without activating: never steal focus

    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        TICK_S, view, "tick:", None, True)
    return window, view


def _read_stdin(handle: Callable[[AnyMessage], None], stop: Callable[[], None]) -> None:
    """Forward each parsed line to the main thread; end of input ends the process."""
    try:
        for line in sys.stdin:
            msg = parse(line)
            if msg is None:
                continue
            AppHelper.callAfter(handle, msg)
            if isinstance(msg, Quit):
                break
    except Exception:                       # closed pipe, bad encoding: just leave quietly
        pass
    finally:
        AppHelper.callAfter(stop)


def main() -> None:
    """Build one overlay window per display, then run AppKit until EOF or Quit."""
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

    screens = list(NSScreen.screens() or [])
    if not screens:
        return
    frames = _screen_frames(screens)
    main_index = _main_index(frames)
    main_height = frames[main_index][3]

    panels = [
        _build_panel(screen, frames, main_height, index, main_index)
        for index, screen in enumerate(screens)
    ]
    views = [view for _window, view in panels]

    stopped = threading.Event()

    def stop() -> None:
        if stopped.is_set():
            return
        stopped.set()
        AppHelper.stopEventLoop()

    def handle(msg: AnyMessage) -> None:
        if isinstance(msg, Quit):
            stop()
        else:
            for view in views:
                view.apply_message(msg)

    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    threading.Thread(target=_read_stdin, args=(handle, stop), name="overlay-stdin", daemon=True).start()
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
