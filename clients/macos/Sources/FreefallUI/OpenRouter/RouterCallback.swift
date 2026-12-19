import Foundation

enum RouterCallback {
    static func callbackURL(state: String) throws -> URL {
        var components = URLComponents()
        components.scheme = RouterConstants.callbackScheme
        components.host = RouterConstants.callbackHost
        components.path = "\(RouterConstants.callbackPath)/\(state)"

        guard let url = components.url else {
            throw RouterAuthorizationError.invalidCallback
        }

        return url
    }

    static func authorizationURL(callbackURL: URL, challenge: String) throws -> URL {
        var components = URLComponents()
        components.scheme = "https"
        components.host = "openrouter.ai"
        components.path = RouterConstants.callbackPath
        components.queryItems = [
            URLQueryItem(name: "callback_url", value: callbackURL.absoluteString),
            URLQueryItem(name: "code_challenge", value: challenge),
            URLQueryItem(name: "code_challenge_method", value: RouterConstants.codeChallengeMethod),
        ]

        guard let url = components.url else {
            throw RouterAuthorizationError.authenticationFailed
        }

        return url
    }

    static func authorizationCode(from callbackURL: URL, expectedState: String) throws -> String {
        guard let components = URLComponents(url: callbackURL, resolvingAgainstBaseURL: false) else {
            throw RouterAuthorizationError.invalidCallback
        }

        try validateBase(components)

        guard components.path.hasPrefix("\(RouterConstants.callbackPath)/") else {
            throw RouterAuthorizationError.invalidCallback
        }

        let state = String(components.path.dropFirst(RouterConstants.callbackPath.count + 1))
        guard !state.isEmpty, !state.contains("/") else {
            throw RouterAuthorizationError.invalidCallback
        }

        guard state == expectedState else {
            throw RouterAuthorizationError.stateMismatch
        }

        let queryItems = components.queryItems ?? []
        if queryItems.contains(where: { $0.name == "error" }) {
            throw RouterAuthorizationError.authorizationDenied
        }

        guard queryItems.count == 1, queryItems[0].name == "code",
              let code = queryItems[0].value, !code.isEmpty else {
            throw RouterAuthorizationError.invalidCallback
        }

        return code
    }

    private static func validateBase(_ components: URLComponents) throws {
        guard components.scheme == RouterConstants.callbackScheme,
              components.host == RouterConstants.callbackHost,
              components.user == nil, components.password == nil,
              components.port == nil, components.fragment == nil else {
            throw RouterAuthorizationError.invalidCallback
        }
    }
}
