import AirflowCore
import AirflowSetup
import AirflowUI
import SwiftUI

@main @MainActor final class Application: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    private let app: NSApplication
    private let item: NSStatusItem
    private let guide: Guide
    private let windows: Windows
    private let welcome = WelcomeRecord(flags: UserDefaults.standard)
    private let layer = ScreenLayer()
    private let popover = NSPopover()
    private let dismissal = PopoverDismissal()
    private var session: CoreSession?
    private var shouldStart = false
    private var skipped = false
    private var opening = false
    private var shown: MenuIconLook?
    private var images: [MenuIconLook: NSImage] = [:]

    static func main() {
        Design.registerFont()
        let app = NSApplication.shared
        let strings = Strings(language: Locale.preferredLanguages.first ?? "en")
        let root = CoreLocator.support(FileManager.default.homeDirectoryForCurrentUser)
        let bundled = Bundle.main.object(forInfoDictionaryKey: "AirflowSetupURL") as? String
        let bundledPayload = Bundle.main.object(forInfoDictionaryKey: "AirflowBundledPayload") as? Bool ?? false
        let release = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        let source = Source(environment: CoreLocator.normalized(ProcessInfo.processInfo.environment),
                            bundled: bundled, bundledPayload: bundledPayload,
                            resources: Bundle.main.resourceURL, release: release)
        let guide = Guide(setup: Setup(source: source, root: root), strings: strings)
        let login = LoginItemService()
        guide.loginItem = login
        guide.launchAtLogin = login.isEnabled
        let windows = Windows(guide: guide, access: SystemAccess(openSettings: { NSWorkspace.shared.open($0) }),
                              store: ProfileStore(file: CoreLocator.profile(FileManager.default.homeDirectoryForCurrentUser)))
        let delegate = Application(app: app, guide: guide, windows: windows)
        app.setActivationPolicy(.accessory)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    init(app: NSApplication, guide: Guide, windows: Windows) {
        self.app = app
        self.guide = guide
        self.windows = windows
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        configureMenu()
        guide.showTour = { [weak self] in self?.showSetup() }
        guide.showSettings = { [weak self] in
            self?.popover.performClose(nil)
            self?.windows.showSettings()
            self?.app.activate()
        }
        layer.connect = { [weak self] in self?.guide.openProviders() }
        guide.finish = { [weak self] in
            self?.shouldStart = true
            self?.windows.closeSetup()
        }
        windows.closed = { [weak self] in
            guard let self else { return }
            welcome.close()
            if !shouldStart {
                skipped = true
            }
            startIfRequested()
        }
        guide.quit = { [weak self] in self?.quit() }
        guide.accessibilityPane = Self.accessibilityPane
        guide.reopen = Self.relaunch.map { relaunch in
            { [weak self] in
                guard (try? relaunch.start()) != nil else { return }
                self?.quit()
            }
        }
        guide.setup.changed = { [weak self] in self?.progress() }
        welcome.open(for: guide) { showSetup() }
        guide.setup.chooseExtrasIndividually()
        guide.setup.start()
        progress()
    }

    private static var accessibilityPane: AccessibilityPane {
        let system = ProcessInfo.processInfo.operatingSystemVersion

        return AccessibilityPane(major: system.majorVersion, minor: system.minorVersion)
    }

    /// A development copy depends on the environment it was launched with, so it is not opened again.
    private static var relaunch: Relaunch? {
        #if AIRFLOW_DEVELOPMENT
        nil
        #else
        Relaunch(bundle: Bundle.main.bundleURL, processIdentifier: ProcessInfo.processInfo.processIdentifier)
        #endif
    }

    private func configureMenu() {
        images = Dictionary(uniqueKeysWithValues: MenuIconLook.allCases.map { ($0, MenuIcon.image(for: $0)) })
        item.button?.target = self
        item.button?.action = #selector(toggleMenu)
        popover.behavior = .transient
        popover.animates = false
        popover.delegate = self
        let controller = NSHostingController(rootView: Panel(guide))
        controller.sizingOptions = [.preferredContentSize]
        popover.contentViewController = controller
        windows.applyActivation = { [weak self] policy in _ = self?.app.setActivationPolicy(policy) }
        MainMenu.install(in: app, target: self, about: #selector(showAbout), quit: #selector(quitFromMenu),
                         quitTitle: guide.strings.text(.quit))
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        windows.reopen()
        return true
    }

    @objc private func showAbout() {
        guide.page = .about
        guide.showSettings?()
    }

    @objc private func quitFromMenu() {
        quit()
    }

    @objc private func toggleMenu() {
        guard let button = item.button else { return }
        if popover.isShown { popover.performClose(nil) }
        else { popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY) }
    }

    func popoverDidShow(_ notification: Notification) {
        dismissal.begin { [weak self] in self?.popover.close() }
    }

    func popoverDidClose(_ notification: Notification) {
        dismissal.end()
    }

    func applicationDidResignActive(_ notification: Notification) {
        dismissal.dismiss()
    }

    private func progress() {
        let status = guide.status
        let activity = MenuIconActivity(
            state: status.state, isGuiding: status.isGuiding || guide.mode == .guide,
            hasSteps: !status.steps.isEmpty,
            isConversing: guide.isConversing, isDownloading: !guide.setup.allDone || !status.downloads.isEmpty)
        showIcon(MenuIcon.look(for: activity))
        item.button?.toolTip = guide.failure.map(guide.strings.text) ?? "Airflow"
        if guide.setup.requiredDone && session == nil && guide.failure == nil { launch() }
    }

    private func showIcon(_ look: MenuIconLook) {
        guard look != shown else { return }

        shown = look
        item.button?.image = images[look]
    }

    private func launch() {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let environment = guide.setup.source.coreEnvironment(ProcessInfo.processInfo.environment, home: home)
        do {
            let launch = try CoreLocator.locate(environment: environment, home: home)
            layer.coreDirectory = launch.directory
            let session = CoreSession(transport: try ProcessTransport(launch, environment: environment))
            self.session = session
            Task { await observe(session) }
        } catch is CoreLocator.LookupError { guide.failure = .missing }
        catch { guide.failure = .launchFailed }
    }

    private func showSetup() {
        popover.performClose(nil)
        if guide.status.isReady && guide.status.state != .stopped {
            opening = true
            shouldStart = true
            Task { await session?.stop() }
            return
        }
        opening = false
        windows.showSetup()
        app.activate()
    }

    private func startIfRequested() {
        guard !opening, isStartWanted else { return }

        shouldStart = false
        skipped = false
        Task { await session?.start() }
    }

    private var isStartWanted: Bool {
        if shouldStart { return guide.ready && guide.granted && !guide.visible }
        return shouldStartAfterOnboarding(skipped: skipped, granted: guide.granted, setupDone: guide.ready,
                                          windowVisible: guide.visible)
    }

    private func observe(_ session: CoreSession) async {
        let updates = await session.displayUpdates()
        await session.connect()
        for await status in updates {
            await guide.update(status, session: session)
            progress()
            layer.display(status, strings: guide.strings, session: session)
            if opening && status.state == .stopped { showSetup() }
            startIfRequested()
        }
    }

    private func quit() {
        dismissal.end()
        Task {
            await session?.quit()
            app.terminate(nil)
        }
    }
}

extension Source {
    var isBundledPayload: Bool {
        if case .payload = self { return true }
        return false
    }

    func coreEnvironment(_ inherited: [String: String], home: URL) -> [String: String] {
        CoreLocator.childEnvironment(inherited, home: home, isBundledPayload: isBundledPayload)
    }
}
