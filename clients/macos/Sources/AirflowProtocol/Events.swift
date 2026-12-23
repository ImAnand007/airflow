/// Startup capabilities.
public struct Ready: Codable, Equatable, Sendable {
    /// Server release.
    public let coreVersion: String
    /// Initial preferences.
    public let settings: Settings
    /// Installed language codes.
    public let languages: [String]
    /// Available planner accounts, refreshed when the core reports newer ones.
    public var accounts: Accounts
    enum CodingKeys: String, CodingKey { case coreVersion = "core_version", settings, languages, accounts }
}

/// One planner vendor the core reports.
public struct Vendor: Codable, Equatable, Sendable, Identifiable {
    /// Vendor name.
    public let name: String
    /// Keychain and environment name of the vendor's key, when it needs one.
    public let keyEnv: String?
    /// Whether the vendor runs on this Mac.
    public let local: Bool
    /// Whether the vendor is ready to use.
    public let usable: Bool
    enum CodingKeys: String, CodingKey { case name, keyEnv = "key_env", local, usable }

    /// Writes every field, keeping an absent key name as an explicit null like the core.
    public func encode(to encoder: Encoder) throws {
        var fields = encoder.container(keyedBy: CodingKeys.self)
        try fields.encode(name, forKey: .name)
        try fields.encode(keyEnv, forKey: .keyEnv)
        try fields.encode(local, forKey: .local)
        try fields.encode(usable, forKey: .usable)
    }

    /// Vendor name, used to identify the row.
    public var id: String { name }

    /// Returns the same vendor with a different usability.
    public func withUsability(_ isUsable: Bool) -> Vendor {
        Vendor(name: name, keyEnv: keyEnv, local: local, usable: isUsable)
    }
}

/// Local account availability.
public struct Accounts: Codable, Equatable, Sendable {
    /// Claude, ChatGPT and stored key availability.
    public let claude, chatgpt, key: Bool
    /// Every vendor the core can plan with.
    public let vendors: [Vendor]
    private let presentVendors: Bool
    enum CodingKeys: String, CodingKey { case claude, chatgpt, key, vendors }

    /// Reads a core that predates the vendor list.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        claude = try fields.decode(Bool.self, forKey: .claude)
        chatgpt = try fields.decode(Bool.self, forKey: .chatgpt)
        key = try fields.decode(Bool.self, forKey: .key)
        vendors = try fields.decodeIfPresent([Vendor].self, forKey: .vendors) ?? []
        presentVendors = fields.contains(.vendors)
    }

    /// Keeps the vendor list out of the shape an older core reads back.
    public func encode(to encoder: Encoder) throws {
        var fields = encoder.container(keyedBy: CodingKeys.self)
        try fields.encode(claude, forKey: .claude)
        try fields.encode(chatgpt, forKey: .chatgpt)
        try fields.encode(key, forKey: .key)
        if presentVendors { try fields.encode(vendors, forKey: .vendors) }
    }
}

/// Current activity.
public enum CoreState: String, Codable, Sendable, CaseIterable {
    /// Startup, waiting, hearing, planning, executing or off.
    case loading, idle, listening, thinking, acting, stopped
}

/// The app whose window a command works in while another app is in front.
public struct Background: Codable, Equatable, Sendable {
    /// App name.
    public let app: String

    /// Names one app.
    public init(app: String) { self.app = app }
}

/// What the cloud calls of a finished command were.
public struct Spent: Codable, Equatable, Sendable {
    /// The model that took most of its turns, by the provider's id.
    public let model: String
    /// The dollars they cost, reported or estimated; absent when none is known.
    public let costUsd: Double?
    /// Some call was charged and its cost is not known.
    public let costUnknown: Bool?
    enum CodingKeys: String, CodingKey { case model, costUsd = "cost_usd", costUnknown = "cost_unknown" }

    /// Names the model and what is known of the cost.
    public init(model: String, costUsd: Double? = nil, costUnknown: Bool? = nil) {
        self.model = model
        self.costUsd = costUsd
        self.costUnknown = costUnknown
    }
}

/// One activity transition with what it is worth saying about the screen.
public struct Activity: Codable, Equatable, Sendable {
    /// Current activity.
    public let value: CoreState
    /// The command works on a window that is not in front.
    public let background: Background?
    /// A fast model is checking whether the current task is done.
    public let checking: Bool?
    /// The current command runs under guide behaviour, whatever the saved mode.
    public let guiding: Bool?
    /// What the command that just ended used of the cloud, absent when it was solved on this Mac.
    public let spent: Spent?
    /// The command that just ended failed or was halted, whatever errors came before or after it.
    public let failed: Bool?
    enum CodingKeys: String, CodingKey { case value, background, checking, guiding, spent, failed }

    /// Captures an activity and its optional presence.
    public init(_ value: CoreState, background: Background? = nil,
                checking: Bool? = nil, guiding: Bool? = nil, spent: Spent? = nil, failed: Bool? = nil) {
        self.value = value
        self.background = background
        self.checking = checking
        self.guiding = guiding
        self.spent = spent
        self.failed = failed
    }
}

/// Microphone loudness from 0 to 1.
public struct Level: Codable, Equatable, Sendable {
    /// Loudness, never the audio.
    public let value: Double

    /// Rejects a value outside 0 through 1.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        let value = try fields.decode(Double.self, forKey: .value)
        guard (0...1).contains(value) else {
            throw DecodingError.dataCorruptedError(forKey: .value, in: fields,
                                                   debugDescription: "level must be between 0 and 1")
        }
        self.value = value
    }

    /// Names the only field.
    public init(value: Double) { self.value = value }
}

/// A picture of the screen given to the cloud planner: never the picture, its place or the window's text.
public struct Looked: Codable, Equatable, Sendable {
    /// The app whose window was pictured.
    public let app: String
    /// Whether the picture is of a drawing surface of a page rather than of the whole window.
    public let surface: Bool

    /// Names the app and the kind of picture.
    public init(app: String, surface: Bool) {
        self.app = app
        self.surface = surface
    }
}

/// How much stored history was forgotten.
public struct HistorySummary: Codable, Equatable, Sendable {
    /// Stored entries that went.
    public let entries: Int

    /// Counts the entries a clear forgot.
    public init(entries: Int) { self.entries = entries }
}

/// Partial or complete speech.
public struct Transcript: Codable, Equatable, Sendable {
    /// Heard words and language code.
    public let text, lang: String
    /// Whether recognition finished.
    public let final: Bool
}

/// Execution feedback.
public struct Action: Codable, Equatable, Sendable {
    /// Verb and outcome.
    public let line, status: String
    /// One short sentence for the interface.
    public let description: String?
    /// App the action acted in.
    public let app: String?
    /// This action's number and the plan's total, when the length is known.
    public let step, of: Int?
    /// How many times a repetition ran, when the step repeated.
    public let count: Int?
    /// Whether the step counts as done, also when there was nothing left to do.
    package var succeeded: Bool { ["done", "ok", "noop"].contains(status) }
}

/// Response displayed by the client.
public struct Answer: Codable, Equatable, Sendable {
    /// Response and language code.
    public let text, lang: String
}

/// A time-limited question from the safety gate.
public struct Confirmation: Codable, Equatable, Sendable {
    /// Reason for asking.
    public enum Risk: String, Codable, Sendable {
        /// Gate categories.
        case send, delete, pay, credentials, terminal, install, model, board
    }
    /// Request identifier and wording.
    public let id, question: String
    /// Gate category.
    public let risk: Risk
    /// Time until automatic denial.
    public let timeoutSeconds: UInt32
    /// What the question is about: the control and the app.
    public let detail: String?
    enum CodingKeys: String, CodingKey { case id, question, risk, detail, timeoutSeconds = "timeout_s" }
}

/// End of a question.
public struct Closed: Codable, Equatable, Sendable {
    /// How the question ended.
    public enum Reason: String, Codable, Sendable {
        /// User decision, expiry or interruption.
        case answered, timeout, cancelled
    }
    /// Original request.
    public let id: String
    /// Closure cause.
    public let reason: Reason
}

/// Model transfer progress.
public struct Download: Codable, Equatable, Sendable {
    /// Model identifier.
    public let name: String
    /// Received and expected byte counts.
    public let done, total: UInt64
}

/// System access reported by the core.
public struct Permissions: Codable, Equatable, Sendable {
    /// Authorization state.
    public enum Access: String, Codable, Sendable {
        /// Only granted counts as usable.
        case granted, denied, unknown
    }
    /// Privacy pane states.
    public let accessibility, microphone, screenRecording, automation: Access
    enum CodingKeys: String, CodingKey {
        case accessibility, microphone, automation, screenRecording = "screen_recording"
    }
}

/// Core failure report.
public struct Failure: Codable, Equatable, Sendable {
    /// Explanation from the core.
    public let message: String
    /// Whether the core will exit.
    public let fatal: Bool
    /// Why it failed, for a reason the client can lead out of.
    public let reason: String?

    /// Whether the request needs a model and no account is connected.
    public var needsModel: Bool { reason == "needs_model" }
}
