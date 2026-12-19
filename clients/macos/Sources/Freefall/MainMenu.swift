import AppKit

enum MainMenu {
    @MainActor static func install(in application: NSApplication, target: AnyObject, about: Selector, quit: Selector,
                                   quitTitle: String) {
        let main = NSMenu()

        let applicationItem = NSMenuItem()
        main.addItem(applicationItem)
        applicationItem.submenu = applicationMenu(target: target, about: about, quit: quit, quitTitle: quitTitle)

        let edit = NSMenuItem()
        edit.submenu = editingMenu()
        main.addItem(edit)

        let windowItem = NSMenuItem()
        main.addItem(windowItem)
        let windows = windowMenu()
        windowItem.submenu = windows
        application.windowsMenu = windows

        application.mainMenu = main
    }

    private static func applicationMenu(target: AnyObject, about: Selector, quit: Selector, quitTitle: String) -> NSMenu {
        let menu = NSMenu(title: "Freefall")
        let aboutItem = item("About Freefall", about)
        aboutItem.target = target
        let quitItem = item(quitTitle, quit, key: "q")
        quitItem.target = target
        menu.addItem(aboutItem)
        menu.addItem(.separator())
        menu.addItem(item("Hide Freefall", #selector(NSApplication.hide(_:)), key: "h"))
        menu.addItem(.separator())
        menu.addItem(quitItem)
        return menu
    }

    private static func editingMenu() -> NSMenu {
        let menu = NSMenu(title: "Edit")
        menu.addItem(item("Cut", #selector(NSText.cut(_:)), key: "x"))
        menu.addItem(item("Copy", #selector(NSText.copy(_:)), key: "c"))
        menu.addItem(item("Paste", #selector(NSText.paste(_:)), key: "v"))
        menu.addItem(item("Select All", #selector(NSText.selectAll(_:)), key: "a"))
        return menu
    }

    private static func windowMenu() -> NSMenu {
        let menu = NSMenu(title: "Window")
        menu.addItem(item("Minimize", #selector(NSWindow.performMiniaturize(_:)), key: "m"))
        menu.addItem(item("Close", #selector(NSWindow.performClose(_:)), key: "w"))
        return menu
    }

    private static func item(_ title: String, _ action: Selector, key: String = "") -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.keyEquivalentModifierMask = .command
        return item
    }
}
