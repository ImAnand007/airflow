import FreefallCore
import FreefallUI
import SwiftUI

@MainActor final class Windows: NSObject, NSWindowDelegate {
    private let guide: Guide
    private let permissions: Permissions
    private let store: ProfileStore
    private let welcome = ClientWindow(size: Design.welcome)
    private let settings = ClientWindow(size: Design.preferences)
    private var refresh: Task<Void, Never>?
    var closed: (() -> Void)?
    var applyActivation: ((NSApplication.ActivationPolicy) -> Void)?

    init(guide: Guide, access: any Access, store: ProfileStore) {
        self.guide = guide
        self.store = store
        permissions = Permissions(guide: guide, access: access)
        super.init()
        welcome.delegate = self
        welcome.practice = guide
        welcome.title = guide.strings.text(.setup)
        welcome.contentView = Self.hosted(Welcome(guide))
        settings.delegate = self
        settings.title = guide.strings.text(.settings)
        settings.contentView = Self.hosted(Preferences(guide))
    }

    func showSetup() {
        if !guide.visible {
            guide.practice = Practice()
            guide.visible = true
            refresh = Task { [permissions] in await permissions.observe() }
        }
        welcome.makeKeyAndOrderFront(nil)
        updateActivation()
    }

    func closeSetup() { welcome.close() }

    func windowWillClose(_ notification: Notification) {
        if notification.object as? NSWindow === welcome {
            refresh?.cancel()
            guide.visible = false
            closed?()
        }
        updateActivation(excluding: notification.object as? NSWindow)
    }

    func windowDidMiniaturize(_ notification: Notification) {
        updateActivation()
    }

    func windowDidDeminiaturize(_ notification: Notification) {
        updateActivation()
    }

    func reopen() {
        for window in [welcome, settings] where isPresent(window) {
            window.deminiaturize(nil)
            window.makeKeyAndOrderFront(nil)
            return
        }
    }

    func showSettings() {
        if !settings.isVisible {
            loadProfile()
            loadNotes()
        }
        settings.makeKeyAndOrderFront(nil)
        updateActivation()
    }

    private func isPresent(_ window: NSWindow) -> Bool {
        window.isVisible || window.isMiniaturized
    }

    private func updateActivation(excluding closing: NSWindow? = nil) {
        let policy = resolveActivationPolicy(
            isOnboardingPresent: isPresent(welcome) && welcome !== closing,
            isSettingsPresent: isPresent(settings) && settings !== closing)
        applyActivation?(policy)
    }

    private func loadProfile() {
        do {
            guide.profile = try store.read()
            guide.profileError = false
            guide.save = { [weak guide, store] profile in
                do {
                    try store.write(profile)
                    guide?.profileError = false
                    guide?.reloadProfile()
                } catch { guide?.profileError = true }
            }
        } catch {
            guide.save = nil
            guide.profileError = true
        }
    }

    private func loadNotes() {
        guide.notesStore = NotesStore(file: CoreLocator.notes(FileManager.default.homeDirectoryForCurrentUser))
        guide.loadNotes()
    }

    /// The window's buttons sit over the content, so the content fills the window under the title bar.
    private static func hosted<Content: View>(_ view: Content) -> NSView {
        let host = NSHostingView(rootView: view)
        host.safeAreaRegions = []
        return host
    }
}

private final class ClientWindow: NSWindow {
    weak var practice: Guide?
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }

    init(size: CGSize) {
        super.init(contentRect: CGRect(origin: .zero, size: size),
                   styleMask: [.titled, .closable, .miniaturizable, .fullSizeContentView],
                   backing: .buffered, defer: true)
        titlebarAppearsTransparent = true
        titleVisibility = .hidden
        titlebarSeparatorStyle = .none
        isReleasedWhenClosed = false
        backgroundColor = .clear
        isOpaque = false
        isMovableByWindowBackground = true
        hasShadow = true
        center()
    }

    override func resignKey() {
        practice?.practice.cancelHold()
        super.resignKey()
    }

    override func sendEvent(_ event: NSEvent) {
        if event.type == .keyDown && event.modifierFlags.contains(.command) && event.charactersIgnoringModifiers == "w" {
            close()
            return
        }
        guard let guide = practice, guide.canPractice else { return super.sendEvent(event) }
        if event.type == .flagsChanged && event.keyCode == 61 && guide.granted {
            guide.practice.hold(event.modifierFlags.contains(.option))
            return
        }
        guard event.type == .keyDown || event.type == .keyUp else { return super.sendEvent(event) }
        if event.keyCode == 49 && [1, 2].contains(guide.practice.step) {
            if !event.isARepeat { guide.practice.hold(event.type == .keyDown) }
        } else if event.keyCode == 53 && guide.practice.step == 4 {
            if event.type == .keyDown && !event.isARepeat { guide.practice.stop() }
        } else { super.sendEvent(event) }
    }
}
