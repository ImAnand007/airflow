import Foundation
@testable import FreefallUI
import Testing

private let openRouterVerifierBytes = Data((0..<32).map { UInt8($0) })
private let openRouterStateBytes = Data((32..<64).map { UInt8($0) })
private let openRouterExpectedVerifier = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
private let openRouterExpectedState = "ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8"
private let openRouterKey = "fake-key-for-tests"

@MainActor
private func openRouterMakeAuthorization(
    session: OpenRouterFakeSession, transport: OpenRouterFakeTransport
) -> RouterAuthorization {
    let random = OpenRouterFakeRandom(outputs: [openRouterVerifierBytes, openRouterStateBytes])

    return RouterAuthorization(random: random, session: session, transport: transport)
}

@MainActor
private func openRouterAuthorizationError(_ authorization: RouterAuthorization) async -> RouterAuthorizationError? {
    do {
        _ = try await authorization.authorize()
        return nil
    } catch let error as RouterAuthorizationError {
        return error
    } catch {
        return nil
    }
}

@MainActor
private func openRouterSuccessfulSession(code: String = "test-code") -> OpenRouterFakeSession {
    OpenRouterFakeSession { url, _ in
        let callbackURL = try openRouterCallbackURL(from: url)

        return try openRouterCallbackURL(callbackURL, code: code)
    }
}

@Suite struct OpenRouterAuthorizationTests {
    @Test @MainActor func openRouterAuthorizationExchangesPKCECodeForAPIKey() async throws {
        let session = openRouterSuccessfulSession()
        let body = Data("{\"key\":\"\(openRouterKey)\"}".utf8)
        let transport = OpenRouterFakeTransport(statusCode: 200, body: body)
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let key = try await authorization.authorize()

        #expect(key == openRouterKey)
        #expect(session.schemes == ["freefall"])

        let authorizationURL = try #require(session.urls.first)
        let components = try #require(URLComponents(url: authorizationURL, resolvingAgainstBaseURL: false))
        let query = Dictionary(uniqueKeysWithValues: (components.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        #expect(components.scheme == "https")
        #expect(components.host == "openrouter.ai")
        #expect(components.path == "/auth")
        #expect(query == [
            "callback_url": "freefall://openrouter/auth/\(openRouterExpectedState)",
            "code_challenge": RouterPKCE.challenge(for: openRouterExpectedVerifier),
            "code_challenge_method": "S256",
        ])

        let requests = await transport.requests
        #expect(requests.count == 1)

        let request = try #require(requests.first)
        #expect(request.url?.absoluteString == "https://openrouter.ai/api/v1/auth/keys")
        #expect(request.httpMethod == "POST")
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
        #expect(request.value(forHTTPHeaderField: "Accept") == "application/json")

        let payloadData = try #require(request.httpBody)
        let payload = try #require(try JSONSerialization.jsonObject(with: payloadData) as? [String: String])
        #expect(payload == [
            "code": "test-code",
            "code_verifier": openRouterExpectedVerifier,
            "code_challenge_method": "S256",
        ])
    }

    @Test @MainActor func openRouterAuthorizationReportsUserCancellation() async {
        let session = OpenRouterFakeSession { _, _ in
            throw RouterAuthorizationError.cancelled
        }
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data())
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .cancelled)
        #expect(session.urls.count == 1)
        #expect(await transport.requests.isEmpty)
    }

    @Test @MainActor func openRouterAuthorizationMapsTaskCancellationToCancelled() async {
        let session = OpenRouterFakeSession { _, _ in
            throw CancellationError()
        }
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data())
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .cancelled)
        #expect(await transport.requests.isEmpty)
    }

    @Test @MainActor func openRouterAuthorizationRejectsCallbackWithDifferentState() async {
        let session = OpenRouterFakeSession { url, _ in
            guard let callbackURL = URL(string: "freefall://openrouter/auth/other-state") else {
                throw RouterAuthorizationError.invalidCallback
            }

            return try openRouterCallbackURL(callbackURL, code: "test-code")
        }
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data())
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .stateMismatch)
        #expect(await transport.requests.isEmpty)
    }

    @Test @MainActor func openRouterAuthorizationRejectsInvalidCallbackBeforeExchange() async {
        let session = OpenRouterFakeSession { _, _ in
            guard let callbackURL = URL(string: "freefall://evil.example/auth/\(openRouterExpectedState)?code=test-code")
            else {
                throw RouterAuthorizationError.invalidCallback
            }

            return callbackURL
        }
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data())
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .invalidCallback)
        #expect(await transport.requests.isEmpty)
    }

    @Test @MainActor func openRouterAuthorizationStopsWhenSecureRandomFails() async {
        let session = OpenRouterFakeSession { _, _ in
            throw RouterAuthorizationError.invalidCallback
        }
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data())
        let authorization = RouterAuthorization(
            random: OpenRouterFailingRandom(), session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .secureRandomFailed)
        #expect(session.urls.isEmpty)
        #expect(await transport.requests.isEmpty)
    }

    @Test @MainActor func openRouterAuthorizationRejectsRedirectsWithoutFollowing() async {
        let session = openRouterSuccessfulSession()
        let transport = OpenRouterFakeTransport(
            statusCode: 302, body: Data("{\"key\":\"\(openRouterKey)\"}".utf8))
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .exchangeFailed)
        #expect(await transport.requests.count == 1)
    }

    @Test @MainActor func openRouterAuthorizationRejectsMalformedKeyResponse() async {
        let session = openRouterSuccessfulSession()
        let transport = OpenRouterFakeTransport(
            statusCode: 200, body: Data("{\"key\":\"\",\"detail\":\"test-code\"}".utf8))
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .invalidKey)
        #expect(await transport.requests.count == 1)
    }

    @Test @MainActor func openRouterAuthorizationErrorsDoNotLeakCredentials() async {
        let session = openRouterSuccessfulSession(code: "secret-code-value")
        let body = Data("{\"message\":\"secret-code-value \(openRouterExpectedVerifier)\"}".utf8)
        let transport = OpenRouterFakeTransport(statusCode: 401, body: body)
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .exchangeFailed)

        guard let error else { return }

        let descriptions = [String(describing: error), error.localizedDescription, String(reflecting: error)]
        for description in descriptions {
            #expect(!description.contains("secret-code-value"))
            #expect(!description.contains(openRouterExpectedVerifier))
            #expect(!description.contains(openRouterKey))
        }
    }

    @Test @MainActor func openRouterAuthorizationMapsTransportFailureToExchangeFailure() async {
        let session = openRouterSuccessfulSession()
        let transport = OpenRouterFakeTransport(response: .failure(URLError(.notConnectedToInternet)))
        let authorization = openRouterMakeAuthorization(session: session, transport: transport)

        let error = await openRouterAuthorizationError(authorization)

        #expect(error == .exchangeFailed)
        #expect(await transport.requests.count == 1)
    }
}
