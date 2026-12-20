import FreefallCore
import FreefallProtocol
import Foundation

/// One selectable setting.
public struct Choice: Sendable {
    /// Localized label.
    public let title: String
    /// Core-selected option.
    public let checked: Bool
    /// Patch to submit on selection.
    public let changes: Changes
}

/// A menu or picker with a single selection.
public struct Preference: Sendable {
    /// Share the account choice before and after the handshake.
    public static func planner(_ account: Account, strings: Strings) -> Self {
        Preference(strings.text(.account), options: Account.allCases, selected: account,
                   field: \.account, name: strings.name)
    }

    /// Automatic first, then every installed pack, keeping a saved language that is no longer installed.
    public static func languages(_ installed: [String], selected: String, strings: Strings) -> Self {
        var codes = ["auto"]
        for code in installed + [selected] where !codes.contains(code) {
            codes.append(code)
        }
        return Preference(strings.text(.language), options: codes, selected: selected,
                          field: \.language, name: strings.name)
    }

    /// Localized setting name.
    public let title: String
    /// Options in presentation order.
    public let choices: [Choice]

    init<T: Equatable>(_ title: String, options: [T], selected: T,
                       field: WritableKeyPath<Changes, T?>, name: (T) -> String) {
        self.title = title
        choices = options.map { Choice(title: name($0), checked: $0 == selected, changes: Changes(field, $0)) }
    }
}

/// A permission the client can ask macOS for.
public enum PermissionKind: Sendable, Equatable {
    /// Hearing the person.
    case microphone
    /// Reading and touching the screen.
    case accessibility
    /// Watching the keyboard for the stop and hold keys.
    case inputMonitoring
}

/// Microphone authorization as the client reads it from the system.
public enum MicrophoneState: Equatable, Sendable {
    /// Never asked, so the app is not listed in Privacy settings yet.
    case notAsked
    /// Asked and refused, or blocked by the system.
    case refused
    /// Allowed.
    case granted
}

/// The next step towards a permission the person has not granted.
public enum PermissionAction: Equatable, Sendable {
    /// Ask the system, which also lists the app in Privacy settings.
    case askSystem
    /// The app is already listed: open its Privacy switch.
    case openSettings
    /// Nothing is missing.
    case nothing
}

/// The next step towards Accessibility trust.
public enum TrustAction: Equatable, Sendable {
    /// Show the system prompt, which also lists the app, then open its switch.
    case prompt
    /// Nothing is missing.
    case nothing
}

/// What the microphone authorization state calls for.
public func microphoneAction(for state: MicrophoneState) -> PermissionAction {
    switch state {
    case .notAsked: .askSystem
    case .refused: .openSettings
    case .granted: .nothing
    }
}

/// What the Input Monitoring state calls for.
public func inputMonitoringAction(granted: Bool) -> PermissionAction {
    granted ? .nothing : .askSystem
}

/// What the Accessibility trust state calls for.
public func accessibilityAction(trusted: Bool) -> TrustAction {
    trusted ? .nothing : .prompt
}

/// One permission the guide can ask for, as its row shows it.
public struct Permission: Sendable, Equatable {
    /// Which permission.
    public let kind: PermissionKind
    /// Whether the system already granted it.
    public let granted: Bool
    /// Whether macOS refused the microphone, so only its Settings pane can change it.
    public let needsSettings: Bool
}

/// A missing permission, its Privacy switch and whether the client can ask.
public struct PermissionLink: Sendable {
    /// Localized permission.
    public let title: String
    /// Fixed local deep link.
    public let url: URL
    /// Set when the client can ask the system instead of only opening the pane.
    public let permission: PermissionKind?

    static func missing(_ permissions: Permissions?, strings: Strings) -> [Self] {
        guard let permissions else { return [] }
        let panes: [(Permissions.Access, Strings.Label, String, PermissionKind?)] = [
            (permissions.accessibility, .accessibility, "Accessibility", .accessibility),
            (permissions.microphone, .microphone, "Microphone", .microphone),
            (permissions.screenRecording, .recording, "ScreenCapture", nil),
            (permissions.automation, .inputMonitoring, "ListenEvent", .inputMonitoring),
        ]
        return panes.compactMap { access, label, pane, permission in
            let address = "x-apple.systempreferences:com.apple.preference.security?Privacy_\(pane)"
            guard access != .granted, let url = URL(string: address) else { return nil }
            return Self(title: strings.text(label), url: url, permission: permission)
        }
    }
}

/// Menu and preferences derived from the same acknowledged snapshot.
public struct MenuModel: Sendable {
    /// SF Symbol for the status item.
    public let symbol: String
    /// Activity or connection problem.
    public let line: String
    /// Whether the toggle starts listening.
    public let starts: Bool
    /// Listening control title.
    public let toggle: String
    /// Application exit command.
    public let quit: String
    /// Menu subgroups.
    public let groups: [Preference]
    /// Additional preference for the settings window.
    public let holdKey: Preference?
    /// Privacy links in setup order.
    public let missing: [PermissionLink]
    /// Permissions the guide can ask for, in setup order, only the missing ones.
    public let requests: [Permission]
    /// Whether requests run at once or wait for approval.
    public let mode: Mode
    /// Whether a live spoken conversation is on.
    public let isConversing: Bool

    /// Renders activity, access and preference choices.
    public init(_ status: CoreStatus, strings: Strings) {
        let activity = Self.activity(status, strings: strings)
        symbol = activity.0
        line = strings.text(activity.1)
        starts = status.state == .stopped
        toggle = strings.text(starts ? .start : .stop)
        quit = strings.text(.quit)
        mode = status.settings?.mode ?? .act
        isConversing = (status.settings?.conversation ?? .off) != .off
        let links = PermissionLink.missing(status.permissions, strings: strings)
        missing = links
        requests = Self.permissions(links, microphone: status.permissions?.microphone)
        guard let settings = status.settings else {
            groups = []
            holdKey = nil
            return
        }

        groups = [
            .languages(status.capabilities?.languages ?? [], selected: settings.language, strings: strings),
            Preference(strings.text(.activation), options: Activation.allCases, selected: settings.activation,
                       field: \.activation, name: strings.name),
            .planner(settings.account, strings: strings),
        ]
        holdKey = Preference(strings.text(.key), options: HoldKey.allCases, selected: settings.holdKey,
                             field: \.holdKey, name: strings.name)
    }

    private static func permissions(_ links: [PermissionLink], microphone: Permissions.Access?) -> [Permission] {
        links.compactMap { link in
            guard let kind = link.permission else { return nil }
            return Permission(kind: kind, granted: false, needsSettings: kind == .microphone && microphone == .denied)
        }
    }

    private static func hasMissingRequiredPermission(_ permissions: Permissions?) -> Bool {
        guard let permissions else { return false }
        return permissions.accessibility != .granted || permissions.microphone != .granted
            || permissions.automation != .granted
    }

    private static func activity(_ status: CoreStatus, strings: Strings) -> (String, Strings.Label) {
        if let issue = status.issue {
            return ("exclamationmark.triangle", issue == .invalidRecord ? .invalid : .disconnected)
        }
        if hasMissingRequiredPermission(status.permissions) {
            return ("exclamationmark.triangle", .refresh)
        }
        switch status.state {
        case .loading: return ("hourglass", .loading)
        case .idle:
            if let settings = status.settings, settings.activation == .hold {
                return ("mic", .holdHint(strings.name(settings.holdKey)))
            }
            return ("mic", .idle)
        case .listening: return ("waveform", .listening)
        case .thinking: return ("ellipsis.circle", .thinking)
        case .acting: return ("cursorarrow.rays", .acting)
        case .stopped: return ("mic.slash", .stopped)
        }
    }
}
