import FreefallCore
import FreefallProtocol
import FreefallSetup
import Observation

@MainActor @Observable public final class Guide {
    public let setup: Setup
    public let strings: Strings
    public var visible = false
    package var status = CoreStatus()
    package var practice = Practice()
    package var microphone = false
    package var microphoneNeedsSettings = false
    package var accessibility = false
    package var inputMonitoring = false
    package var grantMicrophone: (() -> Void)?
    package var grantAccessibility: (() -> Void)?
    package var grantInputMonitoring: (() -> Void)?
    package var showTour: (() -> Void)?
    package var showSettings: (() -> Void)?
    package var quit: (() -> Void)?
    package var finish: (() -> Void)?
    package var progressSample: ProgressSummary?
    package var progress: ProgressSummary { progressSample ?? ProgressSummary(self) }
    package var profile = Profile("")
    package var profileError = false
    package var save: ((Profile) -> Void)?
    package var page = SettingsPage.general
    package var settingsSearch = ""
    package var modelSamples: [ModelRow]?
    package var notes: [AppNote] = []
    package var notesError = false
    package var notesStore: NotesStore?
    package var grantScreenRecording: (() -> Void)?
    package var loginItem: (any LoginItem)?
    package var launchAtLogin = false
    package var canPractice: Bool { !status.isReady || status.state == .stopped }
    package var nativeGranted: Bool { microphone && accessibility && inputMonitoring }
    /// Whether requests run at once or wait for approval.
    package var mode: Mode { status.settings?.mode ?? .act }
    /// Whether a live spoken conversation is on.
    package var isConversing: Bool { status.settings?.isConversationActive ?? false }
    /// Recoverable notice from the core, shown until it is dismissed.
    package var warning: String? { status.warning.map { strings.liveWarning(for: $0) } }
    package var granted: Bool {
        isPermissionGranted(.microphone) && isPermissionGranted(.accessibility)
            && isPermissionGranted(.inputMonitoring)
    }
    package var missingPermissions: [Permission] {
        let kinds: [PermissionKind] = [.accessibility, .microphone, .inputMonitoring]
        return kinds.compactMap { kind -> Permission? in
            guard !isPermissionGranted(kind) else { return nil }
            return Permission(kind: kind, granted: false, needsSettings: permissionNeedsSettings(kind))
        }
    }
    package var permissionRelaunchHint: String {
        if strings.spanish {
            return "Después de cambiar un permiso en Ajustes del Sistema > Privacidad y seguridad, "
                + "cerrá y volvé a abrir Freefall."
        }
        return "After changing a permission in System Settings > Privacy & Security, quit and reopen Freefall."
    }

    /// Whether the native client and the latest core check both allow a permission.
    package func isPermissionGranted(_ kind: PermissionKind) -> Bool {
        guard isNativelyGranted(kind) else { return false }
        guard let access = coreAccess(for: kind) else { return true }
        return access == .granted
    }

    /// Whether only System Settings can change the microphone.
    package func permissionNeedsSettings(_ kind: PermissionKind) -> Bool {
        guard kind == .microphone else { return false }
        if !microphone && microphoneNeedsSettings { return true }
        return coreAccess(for: .microphone) == .denied
    }

    private func isNativelyGranted(_ kind: PermissionKind) -> Bool {
        switch kind {
        case .microphone: microphone
        case .accessibility: accessibility
        case .inputMonitoring: inputMonitoring
        }
    }

    private func coreAccess(for kind: PermissionKind) -> Permissions.Access? {
        guard let permissions = status.permissions else { return nil }
        switch kind {
        case .microphone: return permissions.microphone
        case .accessibility: return permissions.accessibility
        case .inputMonitoring: return permissions.automation
        }
    }

    package func needsWelcome(previouslyShown: Bool) -> Bool {
        !previouslyShown || !granted
    }

    package func finishPractice() {
        guard granted else {
            practice = Practice()
            return
        }
        finish?()
    }

    package func toggle() {
        guard let session, !visible else { return }
        let starts = status.state == .stopped
        if starts && !granted {
            showTour?()
            return
        }
        Task {
            if starts { await session.start() } else { await session.stop() }
        }
    }

    /// Ask for one of the three permissions the guide and the menu show.
    package func request(_ permission: PermissionKind) {
        switch permission {
        case .microphone: grantMicrophone?()
        case .accessibility: grantAccessibility?()
        case .inputMonitoring: grantInputMonitoring?()
        }
    }

    func stop() {
        Task { await session?.stop() }
    }

    /// Switch between acting right away and showing each step.
    package func setMode(_ mode: Mode) {
        guard mode != self.mode else { return }
        Task { await select(Changes(\.mode, mode)) }
    }

    /// End the live spoken conversation, if one is on.
    package func stopConversation() {
        guard isConversing else { return }
        Task { await select(Changes(\.conversation, .off)) }
    }

    /// Clear the notice the person has read.
    package func dismissWarning() {
        Task { await session?.dismissWarning() }
    }

    /// Clear the notice and wait until the session has dropped it.
    package func dismissWarningAndWait() async {
        await session?.dismissWarning()
    }

    /// Open the Screen Recording switch a capture warning asks for.
    package func openScreenRecordingSettings() {
        grantScreenRecording?()
    }

    /// Send a request as if the person had spoken it.
    package func say(_ text: String) {
        guard !visible else { return }
        Task { await session?.say(text) }
    }

    package func repeatLast() {
        guard let text = status.transcript?.text, !visible else { return }
        Task { await session?.say(text) }
    }
    public var failure: Strings.Label?
    private var session: CoreSession?
    private var pending: Changes?
    private var account: Account = .auto
    private var connected = false
    private var checkedPermissions = false
    public var ready: Bool { connected && setup.requiredDone }
    public var planner: Preference { .planner(pending?.account ?? account, strings: strings) }

    /// Keep navigation independent of installation and handshake updates.
    public init(setup: Setup, strings: Strings) {
        self.setup = setup
        self.strings = strings
    }

    /// Retain only the latest explicit selection while the core is unavailable.
    public func select(_ changes: Changes) async {
        guard connected, let session else {
            pending = changes
            return
        }
        await session.set(changes)
    }

    private var usabilityOverrides: [String: Bool] = [:]

    /// Every planner vendor the core reports, with explicit local key changes applied.
    package var vendors: [Vendor] {
        let reported = status.capabilities?.accounts.vendors ?? []
        guard !usabilityOverrides.isEmpty else { return reported }

        return reported.map { vendor in
            let account = VendorRegistry.vendor(named: vendor.name)?.account ?? vendor.name
            guard let usability = usabilityOverrides[account] else { return vendor }
            return vendor.withUsability(usability)
        }
    }

    /// Applies an explicit key save or disconnect until the core sends new accounts.
    package func setVendorUsability(_ isUsable: Bool, for account: Account) {
        guard account.requiresKey else { return }
        usabilityOverrides[account.rawValue] = isUsable
    }

    /// Drops one explicit key override so the core's accounts answer stands again.
    package func clearVendorUsability(for account: Account) {
        usabilityOverrides[account.rawValue] = nil
    }

    /// Vendors whose model listing the core has not answered yet.
    package private(set) var listingModels: Set<String> = []
    private var listingRevisions: [String: UInt64] = [:]

    private var isCoreDisconnected: Bool {
        status.issue != nil || (status.state == .stopped && !status.isReady)
    }

    /// Model ids the core reported for one vendor, hidden while a fresh listing is pending.
    package func models(for vendor: String) -> [String] {
        guard !listingModels.contains(vendor), !isCoreDisconnected else { return [] }
        return status.modelsByVendor[vendor] ?? []
    }

    /// Store one vendor's API key in the core and keep no copy here.
    package func setKey(vendor: String, value: String) async {
        await session?.setKey(vendor: vendor, value: value)
    }

    /// Ask the core which models a vendor offers, once per selection while the answer is pending.
    package func listModels(vendor: String) async {
        guard let session, !listingModels.contains(vendor), !isCoreDisconnected else { return }

        listingModels.insert(vendor)
        listingRevisions[vendor] = status.modelListingRevision(for: vendor)
        guard await session.listModels(vendor: vendor) else {
            listingModels.remove(vendor)
            listingRevisions[vendor] = nil
            return
        }
    }

    /// Whether the core has yet to answer a model listing for the vendor.
    package func isListingModels(_ vendor: String) -> Bool {
        listingModels.contains(vendor)
    }

    /// Forget what was learnt from past requests.
    public func clearHistory() async {
        guard let session, status.historyClear != .clearing else { return }

        status.beginHistoryClear()
        guard await session.clearHistory() else {
            status.resetHistoryClear()
            return
        }
    }

    /// Read the person's data file again after the editor saved it.
    public func reloadProfile() {
        guard connected, let session else { return }
        Task { await session.reloadProfile() }
    }

    /// Turn the login item on or off and remember what the system answered.
    public func setLaunchAtLogin(_ enabled: Bool) {
        do {
            try loginItem?.setEnabled(enabled)
        } catch {
            launchAtLogin = loginItem?.isEnabled ?? launchAtLogin
            return
        }
        launchAtLogin = loginItem?.isEnabled ?? enabled
    }

    /// Send a queued choice once when the core accepts commands.
    public func update(_ status: CoreStatus, session: CoreSession) async {
        let previousAccounts = self.status.capabilities?.accounts
        if self.session !== session {
            checkedPermissions = false
            clearPendingListings()
            usabilityOverrides.removeAll()
        }
        self.status = status
        self.session = session
        connected = status.isReady
        account = status.settings?.account ?? .auto
        finishAnsweredListings(status)
        if status.capabilities?.accounts != previousAccounts {
            usabilityOverrides.removeAll()
        }
        if status.issue != nil || (status.state == .stopped && !status.isReady) {
            clearPendingListings()
        }
        if status.issue != nil || status.error?.fatal == true { failure = .disconnected }
        await refreshPermissions()
        guard connected, let pending else { return }
        self.pending = nil
        await select(pending)
    }

    private func finishAnsweredListings(_ status: CoreStatus) {
        let answered = listingModels.filter { listingRevisions[$0] != status.modelListingRevision(for: $0) }

        for vendor in answered {
            listingModels.remove(vendor)
            listingRevisions[vendor] = nil
        }
    }

    private func clearPendingListings() {
        listingModels.removeAll()
        listingRevisions.removeAll()
    }

    /// Wait for native approval so the headless child never caches a first-launch denial.
    package func refreshPermissions() async {
        guard nativeGranted, connected, let session else {
            checkedPermissions = false
            return
        }
        guard !checkedPermissions else { return }
        checkedPermissions = true
        await session.checkPermissions()
    }
}

/// Whether the core should start by itself once the person leaves the guide.
package func shouldStartAfterOnboarding(skipped: Bool, granted: Bool, setupDone: Bool,
                                        windowVisible: Bool) -> Bool {
    skipped && granted && setupDone && !windowVisible
}
