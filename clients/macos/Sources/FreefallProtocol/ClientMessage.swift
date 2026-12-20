/// Client identification sent before any command.
public struct Hello: Codable, Sendable, Equatable {
    /// Platform name.
    public let client: String
    /// Client release.
    public let clientVersion: String
    enum CodingKeys: String, CodingKey { case client, clientVersion = "client_version" }

    /// Identifies this build.
    public init(client: String, version: String) {
        self.client = client
        clientVersion = version
    }
}

/// A typed request.
public struct Say: Codable, Sendable, Equatable {
    /// Request text.
    public let text: String
    /// Optional language override.
    public let lang: String?

    /// Uses automatic detection unless specified.
    public init(_ text: String, lang: String? = nil) {
        self.text = text
        self.lang = lang
    }
}

/// A decision tied to one request.
public struct Reply: Codable, Sendable, Equatable {
    /// Request identifier.
    public let id: String
    /// Explicit approval.
    public let accept: Bool

    /// Captures the person's answer.
    public init(id: String, accept: Bool) {
        self.id = id
        self.accept = accept
    }
}

/// Whether an entry in the private list is an app or a site.
public enum PrivacyKind: String, Codable, Sendable, CaseIterable {
    /// A bundle id, such as com.example.app.
    case app
    /// A host name, such as example.com.
    case site
}

/// One app or site the person never sends to the cloud.
public struct PrivacyEntry: Codable, Sendable, Equatable {
    /// Which kind of value this is.
    public let kind: PrivacyKind
    /// Bundle id or host name.
    public let value: String

    /// Adds or removes one entry.
    public init(kind: PrivacyKind, value: String) {
        self.kind = kind
        self.value = value
    }
}

/// One vendor's API key handed to the core.
public struct KeySet: Codable, Sendable, Equatable {
    /// Vendor name.
    public let vendor: String
    /// Key value.
    public let value: String

    /// Names the vendor and its key.
    public init(vendor: String, value: String) {
        self.vendor = vendor
        self.value = value
    }
}

/// Asks the core for one vendor's model ids.
public struct ModelsList: Codable, Sendable, Equatable {
    /// Vendor name.
    public let vendor: String

    /// Names the vendor.
    public init(vendor: String) { self.vendor = vendor }
}

/// Commands on the child's standard input.
public enum ClientMessage: Message {
    /// Begin the session.
    case hello(Hello)
    /// Listening and command controls.
    case start, stop, cancel
    /// Submit text.
    case say(Say)
    /// Update preferences.
    case settingsSet(Changes)
    /// Store one vendor's API key.
    case keySet(KeySet)
    /// Ask for one vendor's model ids.
    case modelsList(ModelsList)
    /// Keep one app or site off the cloud.
    case privacyAdd(PrivacyEntry)
    /// Drop one of the person's own entries.
    case privacyRemove(PrivacyEntry)
    /// Forget what was learnt from past requests.
    case historyClear
    /// Read the person's data file again.
    case profileReload
    /// Answer a question.
    case confirmReply(Reply)
    /// Refresh permissions.
    case permissionsCheck
    /// End the session.
    case quit

    /// Wire discriminator.
    public var type: String {
        switch self {
        case .hello: "hello"
        case .start: "start"
        case .stop: "stop"
        case .cancel: "cancel"
        case .say: "say"
        case .settingsSet: "settings_set"
        case .keySet: "key_set"
        case .modelsList: "models_list"
        case .privacyAdd: "privacy_add"
        case .privacyRemove: "privacy_remove"
        case .historyClear: "history_clear"
        case .profileReload: "profile_reload"
        case .confirmReply: "confirm_reply"
        case .permissionsCheck: "permissions_check"
        case .quit: "quit"
        }
    }

    /// Decodes a flat command.
    public init(from decoder: Decoder) throws {
        switch try Self.tag(decoder) {
        case "hello": self = .hello(try Hello(from: decoder))
        case "start": self = .start
        case "stop": self = .stop
        case "cancel": self = .cancel
        case "say": self = .say(try Say(from: decoder))
        case "settings_set":
            let fields = try decoder.container(keyedBy: Field.self)
            let changes = try fields.decode(Changes.self, forKey: .changes)
            guard changes.account?.isValidWireAccount ?? true else { throw ProtocolError.invalid }
            guard changes.judgeModel.map(JudgeModel.isValid) ?? true else { throw ProtocolError.invalid }
            self = .settingsSet(changes)
        case "key_set": self = .keySet(try KeySet(from: decoder))
        case "models_list": self = .modelsList(try ModelsList(from: decoder))
        case "privacy_add": self = .privacyAdd(try PrivacyEntry(from: decoder))
        case "privacy_remove": self = .privacyRemove(try PrivacyEntry(from: decoder))
        case "history_clear": self = .historyClear
        case "profile_reload": self = .profileReload
        case "confirm_reply": self = .confirmReply(try Reply(from: decoder))
        case "permissions_check": self = .permissionsCheck
        case "quit": self = .quit
        default: try Self.unknown()
        }
    }

    /// Encodes the header and command fields together.
    public func encode(to encoder: Encoder) throws {
        var fields = try header(encoder)
        switch self {
        case .hello(let hello): try hello.encode(to: encoder)
        case .say(let request): try request.encode(to: encoder)
        case .settingsSet(let changes): try fields.encode(changes, forKey: .changes)
        case .keySet(let key): try key.encode(to: encoder)
        case .modelsList(let request): try request.encode(to: encoder)
        case .privacyAdd(let entry), .privacyRemove(let entry): try entry.encode(to: encoder)
        case .confirmReply(let reply): try reply.encode(to: encoder)
        case .start, .stop, .cancel, .historyClear, .profileReload, .permissionsCheck, .quit: break
        }
    }
}
