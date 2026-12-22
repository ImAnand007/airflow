/// Model ids one vendor offers.
public struct Models: Codable, Sendable, Equatable {
    /// Vendor name.
    public let vendor: String
    /// Model identifiers.
    public let ids: [String]

    /// Names the vendor and its model ids.
    public init(vendor: String, ids: [String]) {
        self.vendor = vendor
        self.ids = ids
    }
}

/// Records on the child's standard output.
public enum CoreMessage: Message {
    /// Handshake response.
    case ready(Ready)
    /// Accounts refreshed after a key changed.
    case accounts(Accounts)
    /// Activity transition.
    case state(Activity)
    /// Speech update.
    case transcript(Transcript)
    /// Execution outcome.
    case action(Action)
    /// Agent response.
    case answer(Answer)
    /// Ask for a decision.
    case confirmRequest(Confirmation)
    /// Dismiss a decision.
    case confirmClosed(Closed)
    /// Screen annotation.
    case overlay(Overlay)
    /// Model progress.
    case download(Download)
    /// Privacy access.
    case permissions(Permissions)
    /// Updated preferences.
    case settings(Settings)
    /// Model ids for one vendor.
    case models(Models)
    /// How much history was forgotten.
    case historyCleared(HistorySummary)
    /// What was learned in each app.
    case learned(Learned)
    /// Microphone loudness.
    case level(Level)
    /// A picture of the screen went to the cloud planner.
    case looked(Looked)
    /// Recoverable notice.
    case warning(String)
    /// Failure report.
    case error(Failure)
    /// Orderly shutdown.
    case bye

    /// A plain activity, for callers and tests that say nothing about the screen.
    public static func state(_ value: CoreState) -> Self { .state(Activity(value)) }

    /// Wire discriminator.
    public var type: String {
        switch self {
        case .ready: "ready"
        case .accounts: "accounts"
        case .state: "state"
        case .transcript: "transcript"
        case .action: "action"
        case .answer: "answer"
        case .confirmRequest: "confirm_request"
        case .confirmClosed: "confirm_closed"
        case .overlay: "overlay"
        case .download: "download"
        case .permissions: "permissions"
        case .settings: "settings"
        case .models: "models"
        case .historyCleared: "history_cleared"
        case .learned: "learned"
        case .level: "level"
        case .looked: "looked"
        case .warning: "warning"
        case .error: "error"
        case .bye: "bye"
        }
    }

    /// Dispatches on the record tag.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: Field.self)
        switch try Self.tag(decoder) {
        case "ready": self = .ready(try Ready(from: decoder))
        case "accounts": self = .accounts(try fields.decode(Accounts.self, forKey: .accounts))
        case "state": self = .state(try Activity(from: decoder))
        case "transcript": self = .transcript(try Transcript(from: decoder))
        case "action": self = .action(try Action(from: decoder))
        case "answer": self = .answer(try Answer(from: decoder))
        case "confirm_request": self = .confirmRequest(try Confirmation(from: decoder))
        case "confirm_closed": self = .confirmClosed(try Closed(from: decoder))
        case "overlay": self = .overlay(try Overlay(from: decoder))
        case "download": self = .download(try Download(from: decoder))
        case "permissions": self = .permissions(try Permissions(from: decoder))
        case "settings": self = .settings(try fields.decode(Settings.self, forKey: .settings))
        case "models": self = .models(try Models(from: decoder))
        case "history_cleared": self = .historyCleared(try HistorySummary(from: decoder))
        case "learned": self = .learned(try Learned(from: decoder))
        case "level": self = .level(try Level(from: decoder))
        case "looked": self = .looked(try Looked(from: decoder))
        case "warning": self = .warning(try fields.decode(String.self, forKey: .message))
        case "error": self = .error(try Failure(from: decoder))
        case "bye": self = .bye
        default: try Self.unknown()
        }
    }

    /// Writes the flat event representation.
    public func encode(to encoder: Encoder) throws {
        var fields = try header(encoder)
        switch self {
        case .ready(let ready): try ready.encode(to: encoder)
        case .accounts(let accounts): try fields.encode(accounts, forKey: .accounts)
        case .state(let activity): try activity.encode(to: encoder)
        case .transcript(let transcript): try transcript.encode(to: encoder)
        case .action(let action): try action.encode(to: encoder)
        case .answer(let answer): try answer.encode(to: encoder)
        case .confirmRequest(let question): try question.encode(to: encoder)
        case .confirmClosed(let closure): try closure.encode(to: encoder)
        case .overlay(let overlay): try overlay.encode(to: encoder)
        case .download(let download): try download.encode(to: encoder)
        case .permissions(let permissions): try permissions.encode(to: encoder)
        case .settings(let settings): try fields.encode(settings, forKey: .settings)
        case .models(let list): try list.encode(to: encoder)
        case .historyCleared(let summary): try summary.encode(to: encoder)
        case .learned(let summary): try summary.encode(to: encoder)
        case .level(let level): try level.encode(to: encoder)
        case .looked(let picture): try picture.encode(to: encoder)
        case .warning(let message): try fields.encode(message, forKey: .message)
        case .error(let failure): try failure.encode(to: encoder)
        case .bye: break
        }
    }
}
