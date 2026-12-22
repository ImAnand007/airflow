import AppKit
import SwiftUI

struct SheetNotOpened: Error {}

/// A window that is never put on screen: it keeps the sheet a page opens instead of showing it.
@MainActor final class SheetKeeper: NSWindow {
    private static let size = NSRect(x: 0, y: 0, width: 700, height: 900)
    private static let attempts = 250
    private static let pause = Duration.milliseconds(20)
    private static let settling = Duration.milliseconds(150)
    private var opened: NSWindow?

    /// SwiftUI only opens the sheets of a visible window.
    override var isVisible: Bool { true }

    init(_ view: AnyView) {
        super.init(contentRect: Self.size, styleMask: [.titled], backing: .buffered, defer: true)
        isReleasedWhenClosed = false
        contentView = NSHostingView(rootView: view.environment(\.colorScheme, .light))
    }

    override func beginSheet(_ sheet: NSWindow, completionHandler: ((NSApplication.ModalResponse) -> Void)?) {
        opened = sheet
    }

    /// What the open sheet holds, once the page has asked for it.
    func sheet() async throws -> NSView {
        contentView?.layoutSubtreeIfNeeded()
        for _ in 0..<Self.attempts where opened == nil { try await Task.sleep(for: Self.pause) }
        guard let content = opened?.contentView else { throw SheetNotOpened() }

        try await settle()
        return content
    }

    /// Let the open sheet draw what changed.
    func settle() async throws { try await Task.sleep(for: Self.settling) }
}

extension NSView {
    func descendant<View: NSView>(_ kind: View.Type) -> View? {
        subviews.lazy.compactMap { $0 as? View ?? $0.descendant(kind) }.first
    }
}

extension NSWindow {
    /// The items of every context menu down the leading side of the window, and whether each can be chosen.
    func contextMenuItems(atEach step: CGFloat = 20) -> [String: Bool] {
        guard let contentView else { return [:] }

        let points = stride(from: step, to: contentView.bounds.height, by: step).map { NSPoint(x: 100, y: $0) }
        let items = points.compactMap(rightPress).compactMap(contentView.menu).flatMap { menu in
            menu.update()
            return menu.items
        }
        return Dictionary(items.map { ($0.title, $0.isEnabled) }, uniquingKeysWith: { $0 && $1 })
    }

    private func rightPress(at point: NSPoint) -> NSEvent? {
        NSEvent.mouseEvent(with: .rightMouseDown, location: point, modifierFlags: [], timestamp: 0,
                           windowNumber: windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: 1)
    }
}
