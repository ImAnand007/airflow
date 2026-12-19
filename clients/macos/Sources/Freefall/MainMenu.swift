import AppKit
import Foundation
import FreefallUI

enum MainMenu {
    @MainActor static func install(in application: NSApplication, target: AnyObject, about: Selector, quit: Selector,
                                   quitTitle: String) {
        let strings = Strings(language: Locale.preferredLanguages.first ?? "en")
        let main = NSMenu()

        let applicationItem = NSMenuItem()
        main.addItem(applicationItem)
        applicationItem.submenu = applicationMenu(
            target: target, about: about, quit: quit, quitTitle: quitTitle, strings: strings)

        let edit = NSMenuItem()
        edit.submenu = editingMenu(strings: strings)
        main.addItem(edit)

        let windowItem = NSMenuItem()
        main.addItem(windowItem)
        let windows = windowMenu(strings: strings)
        windowItem.submenu = windows
        application.windowsMenu = windows

        application.mainMenu = main
    }

    private static func applicationMenu(
        target: AnyObject, about: Selector, quit: Selector, quitTitle: String, strings: Strings
    ) -> NSMenu {
        let menu = NSMenu(title: "Freefall")
        let aboutItem = item(strings.menu(.about), about)
        aboutItem.target = target
        let quitItem = item(quitTitle, quit, key: "q")
        quitItem.target = target
        menu.addItem(aboutItem)
        menu.addItem(.separator())
        menu.addItem(item(strings.menu(.hide), #selector(NSApplication.hide(_:)), key: "h"))
        menu.addItem(.separator())
        menu.addItem(quitItem)
        return menu
    }

    private static func editingMenu(strings: Strings) -> NSMenu {
        let menu = NSMenu(title: strings.menu(.edit))
        menu.addItem(item(strings.menu(.cut), #selector(NSText.cut(_:)), key: "x"))
        menu.addItem(item(strings.menu(.copy), #selector(NSText.copy(_:)), key: "c"))
        menu.addItem(item(strings.menu(.paste), #selector(NSText.paste(_:)), key: "v"))
        menu.addItem(item(strings.menu(.selectAll), #selector(NSText.selectAll(_:)), key: "a"))
        return menu
    }

    private static func windowMenu(strings: Strings) -> NSMenu {
        let menu = NSMenu(title: strings.menu(.window))
        menu.addItem(item(strings.menu(.minimize), #selector(NSWindow.performMiniaturize(_:)), key: "m"))
        menu.addItem(item(strings.menu(.close), #selector(NSWindow.performClose(_:)), key: "w"))
        return menu
    }

    private static func item(_ title: String, _ action: Selector, key: String = "") -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.keyEquivalentModifierMask = .command
        return item
    }
}
