import Foundation

package enum ConnectionState: String, Sendable {
    case missing, signedOut, connected, unverified, quota, invalid, failed
}

package enum ConnectionID: String, CaseIterable, Sendable {
    case key, gemini, vercel, claude, chatgpt

    package var keychainAccount: String? {
        switch self {
        case .key: "OPENROUTER_API_KEY"
        case .gemini: "GEMINI_API_KEY"
        case .vercel: "AI_GATEWAY_API_KEY"
        case .claude, .chatgpt: nil
        }
    }

    package var isAPIKey: Bool {
        keychainAccount != nil
    }
}

package enum ConnectionError: Error, Equatable, Sendable {
    case unknownConnection
    case unsupportedOperation
    case invalidKey
    case validationFailed
    case keychainFailure
    case notInstalled
    case loginFailed
    case notSignedIn
    case commandFailed
    case timedOut
}

package enum KeyValidationOutcome: Sendable, Equatable {
    case valid, quota, invalid, failed
}
