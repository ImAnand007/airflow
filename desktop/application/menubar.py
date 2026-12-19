"""The menu bar item: the only way Freefall runs from a click (`python -m desktop.application.menubar`).

This module draws and nothing else. `app.controller` holds the state machine, the wording and
the choices; here they become an `NSStatusItem` whose title is the state glyph and an `NSMenu`
rebuilt from `Controller.menu_model()`. It is an accessory app: no Dock icon, no window.

Every import of AppKit and PyObjC happens inside `main()`, so a machine without PyObjC can still
import this module. The service reports from its own thread, so `_relay` hands each event to the
main thread with `AppHelper.callAfter` before the controller or the menu is touched.

The one thing this file owns is the outside world: opening the preferences file, opening a
permission's System Settings pane, and quitting. Permissions are granted outside the app, so the
menu re-reads them through `menuNeedsUpdate_` every time it is about to open; a permission granted
in System Settings then disappears from the menu without a restart.
"""
from __future__ import annotations

import os


def load_preferences() -> None:
    """Load the saved privacy settings once before the menu can build a service.

    Settings already loaded or changed in this process are kept, so the menu never replaces
    newer values with what the file held earlier.
    """
    from runtime import preferences

    if preferences.current() != preferences.Preferences():
        return

    preferences.load()


def _service_error() -> str:
    """The message when `runtime.service` cannot be imported, else "".

    The slice this app lives in builds `runtime.service` in another worker; until it exists the
    menu has to say so instead of failing to launch.
    """
    try:
        import runtime.service  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - any import failure is a line in the menu
        return f"{exc.__class__.__name__}: {exc}"
    return ""


def main() -> None:
    """Build the status item and the menu, then run the AppKit loop until the user quits."""
    from AppKit import (
        NSApplication,
        NSApplicationActivationPolicyAccessory,
        NSMenu,
        NSMenuItem,
        NSStatusBar,
        NSVariableStatusItemLength,
        NSWorkspace,
    )
    from Foundation import NSLocale, NSObject, NSURL
    from PyObjCTools import AppHelper

    from .controller import Controller

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

    status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
    menu = NSMenu.alloc().init()
    menu.setAutoenablesItems_(False)        # the controller decides what is enabled

    def open_memory() -> None:
        """Open the preferences file with its default app, or its folder when it is not there yet."""
        path = controller.memory_path()
        workspace = NSWorkspace.sharedWorkspace()
        if os.path.exists(path):
            workspace.openFile_(path)
            return
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        workspace.openURL_(NSURL.fileURLWithPath_(folder))

    def grant_permission(name: str) -> None:
        """Ask the controller for this permission, then open its System Settings pane.

        The controller also triggers macOS' own prompt; the pane is opened either way, because a
        prompt that does not appear leaves the user with the manual path.
        """
        url = controller.grant(name)
        if url:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(url))

    def quit_app() -> None:
        try:
            controller.stop()
        finally:
            app.terminate_(None)

    def apply_event(handler, kind: str, data: dict) -> None:
        """Main thread only: take one service event, then redraw."""
        handler(kind, data)
        refresh()

    cache: dict = {}

    def make_service(lang: str = "auto", brain: str = "auto", on_event=None, activation=None):
        """The controller's factory: the real service, built inside `main()` so importing this
        module never needs it. `_relay` moves its events to the main thread before anything is
        drawn or stored."""
        from runtime.service import Service

        def _relay(kind: str, data: dict) -> None:
            AppHelper.callAfter(apply_event, on_event, kind, data)

        # Stopping and starting again must not load the models again: the service is kept, and
        # replaced only when the language, the engine or the activation settings change. The
        # activation settings are compared by mode and key, the two things the service reads.
        key = (lang, brain, getattr(activation, "mode", None), getattr(activation, "hold_key", None))
        if cache.get("key") != key:
            if cache.get("service") is not None:
                cache["service"].close()
            cache["key"], cache["service"] = key, Service(
                lang=lang, brain=brain, on_event=_relay, activation=activation)
        return cache["service"]

    preferred = (NSLocale.preferredLanguages() or [None])[0]
    load_preferences()
    # The engine the menu shows as chosen is the one in use: "Automatic" only when the user let
    # complex requests go to the cloud (runtime/cloud.py), "Only on this Mac" otherwise.
    from runtime import cloud
    controller = Controller(make_service, brain="auto" if cloud.allowed() else "mlx", preferred_language=preferred)

    # A service that cannot even be imported is a menu line, not a crash on launch.
    import_error = _service_error()
    if import_error:
        controller.handle_event("error", {"message": import_error})

    class MenuTarget(NSObject):
        """The single action target: every item carries what to do in representedObject."""

        def menuAction_(self, sender) -> None:
            action = sender.representedObject() or ""
            name, _, argument = action.partition(":")
            if name == "toggle":
                controller.toggle()
            elif name == "set_language":
                controller.set_language(argument)
            elif name == "set_brain":
                controller.set_brain(argument)
            elif name == "set_activation":
                controller.set_activation(argument)
            elif name == "set_hold_key":
                controller.set_hold_key(argument)
            elif name == "grant":
                grant_permission(argument)
            elif name == "open_memory":
                open_memory()
            elif name == "quit":
                quit_app()
                return
            refresh()

    target = MenuTarget.alloc().init()

    def refresh() -> None:
        """Redraw the glyph and rebuild the menu from the controller. Main thread only."""
        status_item.button().setTitle_(controller.glyph)
        menu.removeAllItems()
        last_group = None
        for spec in controller.menu_model():
            if last_group is not None and spec["group"] != last_group:
                menu.addItem_(NSMenuItem.separatorItem())
            last_group = spec["group"]
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(spec["title"], None, "")
            item.setEnabled_(spec["enabled"])
            if spec["action"]:
                item.setTarget_(target)
                item.setAction_("menuAction:")
                item.setRepresentedObject_(spec["action"])
                if spec["action"] == "quit":
                    item.setKeyEquivalent_("q")
            if spec["checked"]:
                item.setState_(1)
            menu.addItem_(item)

    class MenuDelegate(NSObject):
        """Re-read the permissions and rebuild the menu every time it is about to open.

        A permission is granted outside the app, in System Settings, so reading the state again on
        each open is what makes a granted one disappear from the menu without a restart.
        """

        def menuNeedsUpdate_(self, menu) -> None:
            controller.refresh_permissions()
            refresh()

    # NSMenu keeps only a weak reference to its delegate, so it is held here for the app's life.
    menu_delegate = MenuDelegate.alloc().init()
    menu.setDelegate_(menu_delegate)
    status_item.setMenu_(menu)
    refresh()
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
