from __future__ import annotations

WINDOW_TITLE = "Freefall background benchmark: the user's window"
WINDOW_FRAME = (120.0, 120.0, 640.0, 420.0)


def main() -> int:
    """Show one window with a text view and keep it in front until the benchmark ends the process."""
    from AppKit import (NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered, NSMakeRect,
                        NSScrollView, NSTextView, NSWindow, NSWindowStyleMaskResizable, NSWindowStyleMaskTitled)

    application = NSApplication.sharedApplication()
    application.setActivationPolicy_(NSApplicationActivationPolicyRegular)

    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(*WINDOW_FRAME), NSWindowStyleMaskTitled | NSWindowStyleMaskResizable, NSBackingStoreBuffered, False)
    window.setTitle_(WINDOW_TITLE)
    scroller = NSScrollView.alloc().initWithFrame_(window.contentView().bounds())
    text = NSTextView.alloc().initWithFrame_(scroller.contentView().bounds())
    scroller.setDocumentView_(text)
    window.setContentView_(scroller)

    window.makeKeyAndOrderFront_(None)
    window.makeFirstResponder_(text)
    application.activateIgnoringOtherApps_(True)
    application.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
