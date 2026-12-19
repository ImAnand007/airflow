import Foundation

enum RouterConstants {
    static let authorizationEndpoint = URL(string: "https://openrouter.ai/auth")!
    static let keyExchangeEndpoint = URL(string: "https://openrouter.ai/api/v1/auth/keys")!
    static let callbackScheme = "freefall"
    static let callbackHost = "openrouter"
    static let callbackPath = "/auth"
    static let codeChallengeMethod = "S256"
    static let randomByteCount = 32
}
