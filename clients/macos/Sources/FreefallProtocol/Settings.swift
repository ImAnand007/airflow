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

/// How the agent handles a request.
public enum Mode: String, Codable, CaseIterable, Sendable {
    /// Act on the request right away.
    case act
    /// Show the steps and wait for approval.
    case guide
}

/// Vendor for a live spoken conversation.
public enum Conversation: String, Codable, CaseIterable, Sendable {
    /// No live conversation.
    case off
    /// Gemini live conversation.
    case gemini
    /// OpenAI live conversation.
    case openai
}

/// Planner account: a vendor name the core reports or a vendor:model spec.
public struct Account: RawRepresentable, CaseIterable, Codable, Hashable, Sendable {
    /// Account name or vendor:model spec.
    public let rawValue: String

    /// Wraps any account name the core reports.
    public init(rawValue: String) { self.rawValue = rawValue }

    /// Names an account or a vendor:model spec.
    public init(_ rawValue: String) { self.rawValue = rawValue }

    /// Automatic, provider, stored key or no account.
    public static let auto = Account("auto")
    public static let claude = Account("claude")
    public static let chatgpt = Account("chatgpt")
    public static let key = Account("key")
    public static let gemini = Account("gemini")
    public static let vercel = Account("vercel")
    public static let none = Account("none")

    /// Known accounts in presentation order: automatic, the subscriptions, every vendor, then none.
    public static let allCases: [Account] =
        [.auto, .claude, .chatgpt] + VendorRegistry.all.map { Account($0.account) } + [.none]

    /// Reads the account name or spec as a single string.
    public init(from decoder: Decoder) throws {
        rawValue = try decoder.singleValueContainer().decode(String.self)
    }

    /// Writes the account name or spec as a single string.
    public func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(rawValue)
    }
}

extension Account {
    private static let knownWireAccounts: Set<String> =
        Set(allCases.map(\.rawValue)).union(VendorRegistry.all.map(\.name))

    /// Whether the core accepts this value: a known account or a vendor:model with a single-line model.
    var isValidWireAccount: Bool {
        if Self.knownWireAccounts.contains(rawValue) { return true }

        let parts = rawValue.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2, VendorRegistry.vendor(named: String(parts[0])) != nil else { return false }

        return Self.isSingleLineModel(String(parts[1]))
    }

    private static func isSingleLineModel(_ model: String) -> Bool {
        guard !model.isEmpty else { return false }

        return model == model.trimmingCharacters(in: .whitespacesAndNewlines)
            && !model.contains("\n") && !model.contains("\r")
    }
}

/// The checking model as the wire carries it: one line of at most this many characters, or empty.
enum JudgeModel {
    static let maximumLength = 200

    static func isValid(_ model: String) -> Bool {
        model.count <= maximumLength && !model.unicodeScalars.contains { $0.properties.generalCategory == .control }
            && !model.contains { $0.isNewline }
    }
}

/// The most dollars one request may spend, as the wire carries it.
public enum SpendingLimit {
    /// The choice that lets a request spend without a limit.
    public static let none = 0.0
    /// The limit the core ships with.
    public static let shipped = 10.0
    static let maximum = 1_000.0

    static func isValid(_ dollars: Double) -> Bool { (none...maximum).contains(dollars) }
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
    /// Whether requests run at once or wait for approval.
    public let mode: Mode
    /// Whether the agent speaks its replies.
    public let speakReplies: Bool
    /// Vendor for a live spoken conversation.
    public let conversation: Conversation
    /// Whether the selected live conversation failed to start or stopped unexpectedly.
    public let conversationFailed: Bool
    /// Whether the screen always goes to the model.
    public let lookAlways: Bool
    /// Whether a fast model checks that a task ended as asked.
    public let judge: Bool
    /// Model that checks results, or empty for the planner's own.
    public let judgeModel: String
    /// Whether the sensitive content and pixel text checks are on.
    public let lookStrict: Bool
    /// Whether idle local models give their memory back.
    public let idleRelease: Bool
    /// Whether times and results are recorded on this Mac.
    public let metrics: Bool
    /// Most dollars one request may spend; zero is no limit.
    public let mostUsd: Double
    /// Whether the skills that came with Freefall are known.
    public let shippedSkills: Bool
    private let presentFields: Set<CodingKeys>

    enum CodingKeys: String, CodingKey {
        case language, activation, cloud, account, background, holdKey = "hold_key"
        case showTargets = "show_targets", look
        case mode, speakReplies = "speak_replies", conversation
        case conversationFailed = "conversation_failed", lookAlways = "look_always"
        case judge, judgeModel = "judge_model", lookStrict = "look_strict"
        case idleRelease = "idle_release", metrics, mostUsd = "most_usd"
        case shippedSkills = "shipped_skills"
    }

    /// Whether a live conversation is selected and has not failed.
    public var isConversationActive: Bool { conversation != .off && !conversationFailed }

    /// Reads a core that may predate these fields with the shipped defaults.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        language = try fields.decode(String.self, forKey: .language)
        activation = try fields.decode(Activation.self, forKey: .activation)
        holdKey = try fields.decode(HoldKey.self, forKey: .holdKey)
        cloud = try fields.decode(Cloud.self, forKey: .cloud)
        let accountName = try fields.decode(String.self, forKey: .account)
        guard Account(accountName).isValidWireAccount else { throw ProtocolError.invalid }
        account = Account(accountName)
        background = try fields.decodeIfPresent(Bool.self, forKey: .background) ?? true
        showTargets = try fields.decodeIfPresent(Bool.self, forKey: .showTargets) ?? true
        look = try fields.decodeIfPresent(Bool.self, forKey: .look) ?? true
        mode = try fields.decodeIfPresent(Mode.self, forKey: .mode) ?? .act
        speakReplies = try fields.decodeIfPresent(Bool.self, forKey: .speakReplies) ?? true
        conversation = try fields.decodeIfPresent(Conversation.self, forKey: .conversation) ?? .off
        conversationFailed = try fields.decodeIfPresent(Bool.self, forKey: .conversationFailed) ?? false
        lookAlways = try fields.decodeIfPresent(Bool.self, forKey: .lookAlways) ?? true
        judge = try fields.decodeIfPresent(Bool.self, forKey: .judge) ?? true
        judgeModel = try fields.decodeIfPresent(String.self, forKey: .judgeModel) ?? ""
        guard JudgeModel.isValid(judgeModel) else { throw ProtocolError.invalid }
        lookStrict = try fields.decodeIfPresent(Bool.self, forKey: .lookStrict) ?? false
        idleRelease = try fields.decodeIfPresent(Bool.self, forKey: .idleRelease) ?? true
        metrics = try fields.decodeIfPresent(Bool.self, forKey: .metrics) ?? true
        mostUsd = try fields.decodeIfPresent(Double.self, forKey: .mostUsd) ?? SpendingLimit.shipped
        guard SpendingLimit.isValid(mostUsd) else { throw ProtocolError.invalid }
        shippedSkills = try fields.decodeIfPresent(Bool.self, forKey: .shippedSkills) ?? true
        presentFields = Set(fields.allKeys)
    }

    /// Keeps fields a core older than this build never sent out of the shape it reads back.
    public func encode(to encoder: Encoder) throws {
        var fields = encoder.container(keyedBy: CodingKeys.self)
        try fields.encode(language, forKey: .language)
        try fields.encode(activation, forKey: .activation)
        try fields.encode(holdKey, forKey: .holdKey)
        try fields.encode(cloud, forKey: .cloud)
        try fields.encode(account, forKey: .account)
        try fields.encode(background, forKey: .background)
        try fields.encode(showTargets, forKey: .showTargets)
        try fields.encode(look, forKey: .look)
        if presentFields.contains(.mode) { try fields.encode(mode, forKey: .mode) }
        if presentFields.contains(.speakReplies) { try fields.encode(speakReplies, forKey: .speakReplies) }
        if presentFields.contains(.conversation) { try fields.encode(conversation, forKey: .conversation) }
        if presentFields.contains(.conversationFailed) {
            try fields.encode(conversationFailed, forKey: .conversationFailed)
        }
        if presentFields.contains(.lookAlways) { try fields.encode(lookAlways, forKey: .lookAlways) }
        if presentFields.contains(.judge) { try fields.encode(judge, forKey: .judge) }
        if presentFields.contains(.judgeModel) { try fields.encode(judgeModel, forKey: .judgeModel) }
        if presentFields.contains(.lookStrict) { try fields.encode(lookStrict, forKey: .lookStrict) }
        if presentFields.contains(.idleRelease) { try fields.encode(idleRelease, forKey: .idleRelease) }
        if presentFields.contains(.metrics) { try fields.encode(metrics, forKey: .metrics) }
        if presentFields.contains(.mostUsd) { try fields.encode(mostUsd, forKey: .mostUsd) }
        if presentFields.contains(.shippedSkills) { try fields.encode(shippedSkills, forKey: .shippedSkills) }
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
    /// Act at once or wait for approval.
    public var mode: Mode?
    /// Speak the replies.
    public var speakReplies: Bool?
    /// Vendor for a live spoken conversation.
    public var conversation: Conversation?
    /// Always show the screen to the model.
    public var lookAlways: Bool?
    /// Check results with a fast model.
    public var judge: Bool?
    /// Model that checks results, or empty for the planner's own.
    public var judgeModel: String?
    /// Keep the sensitive content and pixel text checks on.
    public var lookStrict: Bool?
    /// Let idle local models give their memory back.
    public var idleRelease: Bool?
    /// Record times and results on this Mac.
    public var metrics: Bool?
    /// Most dollars one request may spend; zero is no limit.
    public var mostUsd: Double?
    /// Know the skills that came with Freefall.
    public var shippedSkills: Bool?

    /// Wire keys of the fields a change may carry.
    enum CodingKeys: String, CodingKey {
        case language, activation, cloud, account, background, holdKey = "hold_key"
        case showTargets = "show_targets", look
        case mode, speakReplies = "speak_replies", conversation, lookAlways = "look_always"
        case judge, judgeModel = "judge_model", lookStrict = "look_strict"
        case idleRelease = "idle_release", metrics, mostUsd = "most_usd"
        case shippedSkills = "shipped_skills"
    }

    /// Builds a patch from one preference.
    public init<T>(_ field: WritableKeyPath<Self, T?>, _ selection: T) {
        self[keyPath: field] = selection
    }
}
