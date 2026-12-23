import Foundation
import AirflowProtocol

package enum ConnectionState: String, Sendable {
    case missing, signedOut, connected, unverified, quota, invalid, failed
}

package struct ConnectionID: Hashable, Sendable {
    package let rawValue: String

    private static let subscriptions: Set<String> = ["claude", "chatgpt"]

    /// Names a vendor with a key to store, or one of the two CLI subscriptions.
    package init?(rawValue: String) {
        let isSubscription = Self.subscriptions.contains(rawValue)
        guard isSubscription || VendorRegistry.vendor(named: rawValue)?.keyEnv != nil else { return nil }

        self.rawValue = rawValue
    }

    private init(known rawValue: String) {
        self.rawValue = rawValue
    }

    package static let key = ConnectionID(known: "key")
    package static let gemini = ConnectionID(known: "gemini")
    package static let vercel = ConnectionID(known: "vercel")
    package static let claude = ConnectionID(known: "claude")
    package static let chatgpt = ConnectionID(known: "chatgpt")

    /// Keychain and environment name of the vendor's key, nil for a CLI subscription.
    package var keychainAccount: String? {
        VendorRegistry.vendor(named: rawValue)?.keyEnv
    }

    /// Whether the account is connected with an API key.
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
    /// The provider told nothing of the key: it has no free check, or the key may not use the one there is.
    case unchecked
}
