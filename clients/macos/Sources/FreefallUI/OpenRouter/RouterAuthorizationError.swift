import Foundation

/// Failures reported without authorization codes, verifiers or keys.
public enum RouterAuthorizationError: Error, Equatable, Sendable {
    /// The person cancelled the sign in session.
    case cancelled
    /// The callback did not match the expected scheme, host, path or query.
    case invalidCallback
    /// The callback carried a different state than the one generated for the request.
    case stateMismatch
    /// OpenRouter reported that authorization was denied.
    case authorizationDenied
    /// The system sign in session could not be completed.
    case authenticationFailed
    /// A secure random value could not be generated.
    case secureRandomFailed
    /// The authorization code could not be exchanged for a key.
    case exchangeFailed
    /// OpenRouter did not return a usable API key.
    case invalidKey
}

extension RouterAuthorizationError: LocalizedError {
    /// A generic description without credentials.
    public var errorDescription: String? {
        switch self {
        case .cancelled:
            "OpenRouter authorization was cancelled."
        case .invalidCallback:
            "OpenRouter returned an invalid callback."
        case .stateMismatch:
            "OpenRouter returned a callback for a different authorization request."
        case .authorizationDenied:
            "OpenRouter authorization was denied."
        case .authenticationFailed:
            "The OpenRouter sign in session could not be completed."
        case .secureRandomFailed:
            "A secure random value could not be generated."
        case .exchangeFailed:
            "The OpenRouter authorization code could not be exchanged."
        case .invalidKey:
            "OpenRouter did not return a valid API key."
        }
    }
}
