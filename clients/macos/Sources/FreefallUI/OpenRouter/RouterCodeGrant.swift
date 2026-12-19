import Foundation

struct RouterCodeGrant {
    let url: URL
    private let verifier: String
    private let exchange: RouterKeyExchange

    init(random: any RouterRandomSource = SystemRouterRandom(),
         transport: any RouterHTTPTransport = SystemRouterTransport()) throws {
        let proof = try RouterPKCE.generate(random: random)
        var components = URLComponents(url: RouterConstants.authorizationEndpoint, resolvingAgainstBaseURL: false)
        components?.queryItems = [
            URLQueryItem(name: "code_challenge", value: proof.challenge),
            URLQueryItem(name: "code_challenge_method", value: RouterConstants.codeChallengeMethod),
            URLQueryItem(name: "key_label", value: "Freefall")
        ]
        guard let endpoint = components?.url else { throw RouterAuthorizationError.authenticationFailed }
        url = endpoint
        verifier = proof.verifier
        exchange = RouterKeyExchange(transport: transport)
    }

    func redeem(_ input: String) async throws -> String {
        let code = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !code.isEmpty, code.utf8.count <= 4096, !code.hasPrefix("sk-"),
              code.utf8.allSatisfy({ (33...126).contains($0) }) else {
            throw RouterAuthorizationError.invalidCallback
        }
        try Task.checkCancellation()
        return try await exchange.exchange(authorizationCode: code, codeVerifier: verifier)
    }
}
