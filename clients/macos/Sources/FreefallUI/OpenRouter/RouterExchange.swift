import Foundation

struct RouterHTTPResponse: Sendable {
    let statusCode: Int
    let body: Data
}

protocol RouterHTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> RouterHTTPResponse
}

struct RouterKeyExchange: Sendable {
    let transport: any RouterHTTPTransport

    func exchange(authorizationCode: String, codeVerifier: String) async throws -> String {
        let request = try makeRequest(authorizationCode: authorizationCode, codeVerifier: codeVerifier)
        let response: RouterHTTPResponse

        do {
            response = try await transport.send(request)
        } catch {
            throw RouterAuthorizationError.exchangeFailed
        }

        return try parseKey(from: response)
    }

    private func makeRequest(authorizationCode: String, codeVerifier: String) throws -> URLRequest {
        let payload = RouterKeyRequest(code: authorizationCode, codeVerifier: codeVerifier)
        var request = URLRequest(url: RouterConstants.keyExchangeEndpoint)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")

        do {
            request.httpBody = try JSONEncoder().encode(payload)
        } catch {
            throw RouterAuthorizationError.exchangeFailed
        }

        return request
    }

    private func parseKey(from response: RouterHTTPResponse) throws -> String {
        guard (200..<300).contains(response.statusCode) else {
            throw RouterAuthorizationError.exchangeFailed
        }

        guard let payload = try? JSONDecoder().decode(RouterKeyResponse.self, from: response.body),
              !payload.key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw RouterAuthorizationError.invalidKey
        }

        return payload.key
    }
}

private struct RouterKeyRequest: Encodable {
    let code: String
    let codeVerifier: String
    let codeChallengeMethod = RouterConstants.codeChallengeMethod

    enum CodingKeys: String, CodingKey {
        case code
        case codeVerifier = "code_verifier"
        case codeChallengeMethod = "code_challenge_method"
    }
}

private struct RouterKeyResponse: Decodable {
    let key: String
}
