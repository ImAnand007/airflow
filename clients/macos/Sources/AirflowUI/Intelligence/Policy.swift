import Foundation
import AirflowCore
import AirflowProtocol

private let visualModels = Account.key.menuModels.filter(\.vision).map(\.id)
private let routingModels = Account.key.models
private let savedAccounts: [Account] = [.key, .gemini, .vercel, .claude, .chatgpt, .none]
private let policyProfiles = ["balanced", "fast", "precise"]
private let alertPercents = [50, 75, 80, 90, 100]
private let maximumLimitCents = 100_000_000

enum PolicyValidationError: Error, Equatable, Sendable {
    case unknownField(String)
    case invalidProvider
    case invalidProfile
    case invalidModel
    case invalidLimit
    case invalidAlert
    case invalidVisualModel
    case invalidRoutingModel
    case routingRequiresOpenRouter
    case invalidGeminiLive
}

private struct PolicyKey: CodingKey {
    let stringValue: String

    var intValue: Int? { nil }

    init?(stringValue: String) {
        self.stringValue = stringValue
    }

    init?(intValue: Int) {
        return nil
    }
}

extension Account {
    static let subscriptions: [Self] = [.chatgpt, .claude]
    static let gateways: [Self] = [.gemini, .key, .vercel]

    /// Whether the account is connected with a key of its provider.
    var requiresKey: Bool { VendorRegistry.vendor(named: rawValue)?.keyEnv != nil }

    /// Whether the provider can tell, without charging, if a key works.
    var canCheckKey: Bool { KeyCheck.exists(for: rawValue) }

    /// Whether the account can be put to use once its connection ends in a state.
    func isReady(_ state: ConnectionState) -> Bool {
        state == .connected || (requiresKey && state == .unverified)
    }

    var resource: URL? {
        switch self {
        case .key: URL(string: "https://openrouter.ai/settings/keys")
        case .vercel: URL(string: "https://vercel.com/dashboard/ai-gateway")
        case .gemini: URL(string: "https://aistudio.google.com/apikey")
        case .chatgpt: URL(string: "https://developers.openai.com/codex/cli/")
        case .claude: URL(string: "https://code.claude.com/docs/en/setup")
        default: Self.keyPages[rawValue].flatMap(URL.init(string:))
        }
    }

    private static let keyPages = [
        "openai": "https://platform.openai.com/api-keys",
        "anthropic": "https://platform.claude.com/settings/keys",
        "deepseek": "https://platform.deepseek.com/api_keys",
        "groq": "https://console.groq.com/keys",
        "xai": "https://console.x.ai",
        "mistral": "https://console.mistral.ai/api-keys",
        "together": "https://api.together.ai/settings/api-keys",
        "fireworks": "https://app.fireworks.ai/settings/users/api-keys",
        "cerebras": "https://cloud.cerebras.ai",
        "nvidia": "https://build.nvidia.com/settings/api-keys",
        "huggingface": "https://huggingface.co/settings/tokens",
    ]

    var program: String {
        switch self {
        case .chatgpt: "Codex"
        case .claude: "Claude Code"
        case .gemini: "Google AI Studio"
        default: ""
        }
    }

    var menuModels: [PlannerModel] {
        ModelCatalog.shared.models(for: self)
    }

    var models: [String] {
        menuModels.map(\.id)
    }
}

struct IntelligencePolicy: Codable, Equatable {
    var primary = Account.none
    var fallback = Account.none
    var profile = "balanced"
    var model = ""
    var limitCents = 0
    var alertPercent = 80

    var complexModel = ""
    var visualModel = ""
    var recoveryModel = ""
    var reasoning = false
    var adaptive = false
    var allowRecovery = true
    var latencyRouting = false
    var geminiLive = false

    enum CodingKeys: String, CodingKey, CaseIterable {
        case primary, fallback, profile, model, reasoning, adaptive
        case complexModel = "complex_model", visualModel = "visual_model"
        case recoveryModel = "recovery_model", allowRecovery = "allow_recovery"
        case latencyRouting = "latency_routing"
        case limitCents = "limit_cents", alertPercent = "alert_percent"
        case geminiLive = "gemini_live"
    }

    func resumable(in states: [Account: ConnectionState]) -> Account? {
        guard primary != .auto, primary != .none, states[primary] == .connected else { return nil }
        return primary
    }

    mutating func select(_ account: Account) {
        guard primary != account else { return }
        self = Self(primary: account, limitCents: limitCents, alertPercent: alertPercent)
    }

    func validate() throws {
        guard savedAccounts.contains(primary), savedAccounts.contains(fallback) else {
            throw PolicyValidationError.invalidProvider
        }

        guard policyProfiles.contains(profile) else {
            throw PolicyValidationError.invalidProfile
        }

        guard model.isEmpty || primary.models.contains(model) else {
            throw PolicyValidationError.invalidModel
        }

        guard (0...maximumLimitCents).contains(limitCents) else {
            throw PolicyValidationError.invalidLimit
        }

        guard alertPercents.contains(alertPercent) else {
            throw PolicyValidationError.invalidAlert
        }

        if geminiLive && !(primary == .gemini && model.isEmpty && fallback == .none && limitCents == 0) {
            throw PolicyValidationError.invalidGeminiLive
        }

        try validateRoutes()
    }

    func save(to url: URL) throws {
        try validate()
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try JSONEncoder().encode(self).write(to: url, options: .atomic)
    }

    static func read(from url: URL) throws -> Self {
        guard FileManager.default.fileExists(atPath: url.path) else { return Self() }
        return try JSONDecoder().decode(Self.self, from: Data(contentsOf: url))
    }

    static var location: URL {
        CoreLocator.support(FileManager.default.homeDirectoryForCurrentUser).appending(path: "intelligence.json")
    }
}

extension IntelligencePolicy {
    init(from decoder: Decoder) throws {
        let raw = try decoder.container(keyedBy: PolicyKey.self)
        let allowed = Set(CodingKeys.allCases.map(\.rawValue))
        if let unknown = raw.allKeys.first(where: { !allowed.contains($0.stringValue) }) {
            throw PolicyValidationError.unknownField(unknown.stringValue)
        }

        let fields = try decoder.container(keyedBy: CodingKeys.self)
        primary = try fields.decode(Account.self, forKey: .primary)
        fallback = try fields.decode(Account.self, forKey: .fallback)
        profile = try fields.decode(String.self, forKey: .profile)
        model = try fields.decode(String.self, forKey: .model)
        limitCents = try fields.decode(Int.self, forKey: .limitCents)
        alertPercent = try fields.decode(Int.self, forKey: .alertPercent)
        if fields.contains(.complexModel) { complexModel = try fields.decode(String.self, forKey: .complexModel) }
        if fields.contains(.visualModel) { visualModel = try fields.decode(String.self, forKey: .visualModel) }
        if fields.contains(.recoveryModel) { recoveryModel = try fields.decode(String.self, forKey: .recoveryModel) }
        if fields.contains(.reasoning) { reasoning = try fields.decode(Bool.self, forKey: .reasoning) }
        if fields.contains(.adaptive) { adaptive = try fields.decode(Bool.self, forKey: .adaptive) }
        if fields.contains(.allowRecovery) { allowRecovery = try fields.decode(Bool.self, forKey: .allowRecovery) }
        if fields.contains(.latencyRouting) { latencyRouting = try fields.decode(Bool.self, forKey: .latencyRouting) }
        if fields.contains(.geminiLive) { geminiLive = try fields.decode(Bool.self, forKey: .geminiLive) }

        try validate()
    }

    func encode(to encoder: Encoder) throws {
        var fields = encoder.container(keyedBy: CodingKeys.self)
        try fields.encode(primary, forKey: .primary)
        try fields.encode(fallback, forKey: .fallback)
        try fields.encode(profile, forKey: .profile)
        try fields.encode(model, forKey: .model)
        try fields.encode(limitCents, forKey: .limitCents)
        try fields.encode(alertPercent, forKey: .alertPercent)
        try fields.encode(complexModel, forKey: .complexModel)
        try fields.encode(visualModel, forKey: .visualModel)
        try fields.encode(recoveryModel, forKey: .recoveryModel)
        try fields.encode(reasoning, forKey: .reasoning)
        try fields.encode(adaptive, forKey: .adaptive)
        try fields.encode(allowRecovery, forKey: .allowRecovery)
        try fields.encode(latencyRouting, forKey: .latencyRouting)
        // Omit the default so policies saved before this option keep their existing shape.
        if geminiLive { try fields.encode(geminiLive, forKey: .geminiLive) }
    }

    private func validateRoutes() throws {
        guard visualModel.isEmpty || visualModels.contains(visualModel) else {
            throw PolicyValidationError.invalidVisualModel
        }

        guard isAllowedRoutingModel(complexModel), isAllowedRoutingModel(recoveryModel) else {
            throw PolicyValidationError.invalidRoutingModel
        }

        let hasOverride = !complexModel.isEmpty || !visualModel.isEmpty || !recoveryModel.isEmpty
        let hasOption = reasoning || adaptive || !allowRecovery || latencyRouting
        guard primary == .key || !(hasOverride || hasOption) else {
            throw PolicyValidationError.routingRequiresOpenRouter
        }
    }

    private func isAllowedRoutingModel(_ model: String) -> Bool {
        model.isEmpty || routingModels.contains(model)
    }
}
