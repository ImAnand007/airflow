/// How the person starts speaking.
public enum Activation: String, Codable, CaseIterable, Sendable {
    /// Press to talk, wake phrase, or continuous listening.
    case hold, wake, always
}

/// Keys in data/activation.yaml.
public enum HoldKey: String, Codable, CaseIterable, Sendable {
    /// Right Option.
    case option = "right_option"
    /// Right Command.
    case command = "right_command"
    /// Right Control.
    case control = "right_control"
    /// Function keys.
    case fn, f5, f6, f13
}

/// Planner policy.
public enum Cloud: String, Codable, Sendable {
    /// Automatic fallback or local only.
    case auto, off
}

/// Account preference, independent of model selection.
public enum Account: String, Codable, CaseIterable, Sendable {
    /// Automatic, provider, stored key or no account.
    case auto, claude, chatgpt, key, gemini, vercel, none
}

/// Full preferences reported by the core.
public struct Settings: Codable, Equatable, Sendable {
    /// Language pack or auto.
    public let language: String
    /// Speech trigger.
    public let activation: Activation
    /// Push-to-talk key.
    public let holdKey: HoldKey
    /// Cloud policy.
    public let cloud: Cloud
    /// Preferred account.
    public let account: Account
    /// Keep working in the command's window while another app is in front.
    public let background: Bool
    /// Glide the pointer and ring what is about to be touched.
    public let showTargets: Bool
    /// Give the planner a picture when the names of controls are not enough.
    public let look: Bool
    /// The person's own apps that never reach the cloud.
    public let privateApps: [String]
    /// The person's own sites that never reach the cloud.
    public let privateSites: [String]
    /// Let the cloud planner process browser commands when the page address is unreadable.
    public let browserCommands: Bool

    enum CodingKeys: String, CodingKey {
        case language, activation, cloud, account, background, holdKey = "hold_key"
        case showTargets = "show_targets", look
        case privateApps = "private_apps", privateSites = "private_sites"
        case browserCommands = "browser_commands"
    }

    /// Reads a core that may predate these fields with the shipped defaults.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        language = try fields.decode(String.self, forKey: .language)
        activation = try fields.decode(Activation.self, forKey: .activation)
        holdKey = try fields.decode(HoldKey.self, forKey: .holdKey)
        cloud = try fields.decode(Cloud.self, forKey: .cloud)
        account = try fields.decode(Account.self, forKey: .account)
        background = try fields.decodeIfPresent(Bool.self, forKey: .background) ?? false
        showTargets = try fields.decodeIfPresent(Bool.self, forKey: .showTargets) ?? true
        look = try fields.decodeIfPresent(Bool.self, forKey: .look) ?? false
        privateApps = try fields.decodeIfPresent([String].self, forKey: .privateApps) ?? []
        privateSites = try fields.decodeIfPresent([String].self, forKey: .privateSites) ?? []
        browserCommands = try fields.decodeIfPresent(Bool.self, forKey: .browserCommands) ?? false
    }
}

/// Only populated fields are sent to the core.
public struct Changes: Codable, Equatable, Sendable {
    /// Language pack or auto.
    public var language: String?
    /// Speech trigger.
    public var activation: Activation?
    /// Push-to-talk key.
    public var holdKey: HoldKey?
    /// Cloud policy.
    public var cloud: Cloud?
    /// Account preference.
    public var account: Account?
    /// Keep working in another app's window.
    public var background: Bool?
    /// Show the glide and the ring.
    public var showTargets: Bool?
    /// Picture the surface or window for the planner when it has to.
    public var look: Bool?
    /// Let the cloud planner process browser commands when the page address is unreadable.
    public var browserCommands: Bool?

    /// Wire keys of the fields a change may carry.
    enum CodingKeys: String, CodingKey {
        case language, activation, cloud, account, background, holdKey = "hold_key"
        case showTargets = "show_targets", look
        case browserCommands = "browser_commands"
    }

    /// Builds a patch from one preference.
    public init<T>(_ field: WritableKeyPath<Self, T?>, _ selection: T) {
        self[keyPath: field] = selection
    }
}
