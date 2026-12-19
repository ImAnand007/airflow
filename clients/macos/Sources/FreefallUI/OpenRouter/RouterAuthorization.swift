import Foundation

/// Runs the OpenRouter OAuth PKCE flow and returns the account API key.
@MainActor
public final class RouterAuthorization {
    private let random: any RouterRandomSource
    private let session: any RouterWebAuthenticationSession
    private let exchange: RouterKeyExchange

    /// Creates an authorizer backed by the system browser, randomness and transport.
    public init() {
        random = SystemRouterRandom()
        session = SystemRouterWebAuthenticationSession()
        exchange = RouterKeyExchange(transport: SystemRouterTransport())
    }

    init(random: any RouterRandomSource, session: any RouterWebAuthenticationSession,
         transport: any RouterHTTPTransport) {
        self.random = random
        self.session = session
        exchange = RouterKeyExchange(transport: transport)
    }

    /// Opens OpenRouter sign in and returns the exchanged API key.
    public func authorize() async throws -> String {
        let pkce = try RouterPKCE.generate(random: random)
        let state = try RouterPKCE.state(random: random)
        let callbackURL = try RouterCallback.callbackURL(state: state)
        let authorizationURL = try RouterCallback.authorizationURL(callbackURL: callbackURL, challenge: pkce.challenge)
        let returnedURL = try await authenticate(at: authorizationURL)
        try Task.checkCancellation()
        let code = try RouterCallback.authorizationCode(from: returnedURL, expectedState: state)

        return try await exchange.exchange(authorizationCode: code, codeVerifier: pkce.verifier)
    }

    private func authenticate(at url: URL) async throws -> URL {
        do {
            return try await session.authenticate(url: url, callbackScheme: RouterConstants.callbackScheme)
        } catch let error as RouterAuthorizationError {
            throw error
        } catch is CancellationError {
            throw RouterAuthorizationError.cancelled
        } catch {
            throw RouterAuthorizationError.authenticationFailed
        }
    }
}
