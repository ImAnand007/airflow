import Foundation
import FreefallUI
import Testing

@Suite(.serialized)
struct ConnectionValidationTests {
    @Test func openRouterUsesBearerMetadataAndNeverPutsTheKeyInTheURL() async {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"data":{"limit":10,"limit_remaining":9,"usage":1}}"#.utf8))
        )
        let validator = MetadataKeyValidator(session: session)
        let key = "sk-or-test-secret"

        let outcome = await validator.validate(key, for: .key)

        #expect(outcome == .valid)
        let request = ConnectionHTTPStub.requests.first
        #expect(request?.url?.absoluteString == "https://openrouter.ai/api/v1/key")
        #expect(request?.httpMethod == "GET")
        #expect(request?.value(forHTTPHeaderField: "Authorization") == "Bearer \(key)")
        #expect(request?.url?.absoluteString.contains(key) == false)
    }

    @Test func openRouterThrottlingCannotSaveAnUnverifiedKeyAsExhausted() async {
        for status in [402, 429] {
            let session = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: status, body: Data()))
            let validator = MetadataKeyValidator(session: session)
            #expect(await validator.validate("sk-or-test", for: .key) == .failed)
        }
    }

    @Test func openRouterReportsExhaustedMetadataAsQuota() async {
        let exhaustedLimit = Data(#"{"data":{"limit":10,"limit_remaining":0,"usage":10}}"#.utf8)
        let usedUp = Data(#"{"data":{"limit":10,"usage":10}}"#.utf8)

        for body in [exhaustedLimit, usedUp] {
            let session = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: body))
            let validator = MetadataKeyValidator(session: session)
            #expect(await validator.validate("sk-or-test", for: .key) == .quota)
        }
    }

    @Test func geminiUsesItsOwnHeaderAndModelsMetadata() async {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"models":[{"name":"models/gemini"}]}"#.utf8))
        )
        let validator = MetadataKeyValidator(session: session)
        let key = "AIza-test-secret"

        let outcome = await validator.validate(key, for: .gemini)

        #expect(outcome == .valid)
        let request = ConnectionHTTPStub.requests.first
        #expect(request?.url?.host == "generativelanguage.googleapis.com")
        #expect(request?.url?.path == "/v1beta/models")
        #expect(request?.url?.query == "pageSize=1")
        #expect(request?.value(forHTTPHeaderField: "x-goog-api-key") == key)
        #expect(request?.value(forHTTPHeaderField: "Authorization") == nil)
        #expect(request?.url?.absoluteString.contains(key) == false)
    }

    @Test func vercelUsesBearerCreditsMetadata() async {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"balance":"5.00"}"#.utf8))
        )
        let validator = MetadataKeyValidator(session: session)
        let key = "vck-test-secret"

        let outcome = await validator.validate(key, for: .vercel)

        #expect(outcome == .valid)
        let request = ConnectionHTTPStub.requests.first
        #expect(request?.url?.absoluteString == "https://ai-gateway.vercel.sh/v1/credits")
        #expect(request?.value(forHTTPHeaderField: "Authorization") == "Bearer \(key)")
        #expect(request?.url?.absoluteString.contains(key) == false)
    }

    @Test func vercelZeroBalanceIsQuota() async {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"data":{"balance":"0.00"}}"#.utf8))
        )
        let validator = MetadataKeyValidator(session: session)

        #expect(await validator.validate("vck-test", for: .vercel) == .quota)
    }

    @Test func incompleteMetadataCannotAuthorizeAConnection() async {
        for body in ["{}", #"{"balance":"NaN"}"#, #"{"balance":true}"#] {
            let session = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data(body.utf8)))
            #expect(await MetadataKeyValidator(session: session).validate("key", for: .vercel) == .failed)
        }
        let empty = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data(#"{"models":[]}"#.utf8)))
        #expect(await MetadataKeyValidator(session: empty).validate("key", for: .gemini) == .failed)
    }

    @Test func redirectsAreRejectedWithoutFollowingThem() async {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(
                status: 302,
                headers: ["Location": "https://evil.example/collect"],
                body: Data()
            )
        )
        let validator = MetadataKeyValidator(session: session)

        let outcome = await validator.validate("sk-or-test-secret", for: .key)

        #expect(outcome == .failed)
        #expect(ConnectionHTTPStub.requests.count == 1)
        #expect(ConnectionHTTPStub.requests.first?.url?.host == "openrouter.ai")
    }

    @Test func httpAndNetworkFailuresMapToTheExpectedOutcomes() async {
        let invalidSession = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: 401))
        #expect(await MetadataKeyValidator(session: invalidSession).validate("key", for: .key) == .invalid)

        let quotaSession = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: 429))
        #expect(await MetadataKeyValidator(session: quotaSession).validate("key", for: .gemini) == .quota)

        let serverSession = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: 500))
        #expect(await MetadataKeyValidator(session: serverSession).validate("key", for: .vercel) == .failed)

        let offlineSession = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: 0))
        #expect(await MetadataKeyValidator(session: offlineSession).validate("key", for: .key) == .failed)
    }

    @Test func malformedProviderMetadataFailsClosed() async {
        let malformed = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data("not json".utf8)))
        #expect(await MetadataKeyValidator(session: malformed).validate("key", for: .key) == .failed)

        let missingData = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data("{}".utf8)))
        #expect(await MetadataKeyValidator(session: missingData).validate("key", for: .key) == .failed)

        let missingModels = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data("{}".utf8)))
        #expect(await MetadataKeyValidator(session: missingModels).validate("key", for: .gemini) == .failed)

        let errorBody = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"error":"denied"}"#.utf8))
        )
        #expect(await MetadataKeyValidator(session: errorBody).validate("key", for: .vercel) == .failed)
    }

    @Test @MainActor func savingWithValidationUsesTheInjectedSessionBeforeStoring() async throws {
        let keychain = FakeKeychain()
        let preferences = FakePreferences()
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(status: 401, body: Data())
        )
        let connections = AccountConnections(
            keychain: keychain,
            preferences: preferences,
            session: session,
            cli: FakeCLI()
        )

        await expectConnectionError(.invalidKey) {
            try await connections.save("sk-or-rejected", for: "key", validate: true)
        }

        #expect(keychain.saveLog.isEmpty)
        #expect(await connections.status("key") == .missing)
        #expect(ConnectionHTTPStub.requests.count == 1)
        #expect(ConnectionHTTPStub.requests.first?.url?.absoluteString.contains("sk-or-rejected") == false)
    }

    @Test @MainActor func cancellationDoesNotStoreCredentials() async {
        let keychain = FakeKeychain()
        let connections = AccountConnections(keychain: keychain, preferences: FakePreferences(),
                                             validator: FakeValidator(), cli: FakeCLI())
        let operation = Task { @MainActor in
            try await connections.save("test", for: "key", validate: true)
        }
        operation.cancel()
        await #expect(throws: CancellationError.self) { try await operation.value }
        #expect(keychain.saveLog.isEmpty)
    }

    @Test @MainActor func savingWithoutValidationOptInMakesNoNetworkRequest() async throws {
        let keychain = FakeKeychain()
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(status: 401, body: Data())
        )
        let connections = AccountConnections(
            keychain: keychain,
            preferences: FakePreferences(),
            session: session,
            cli: FakeCLI()
        )

        try await connections.save("sk-or-offline", for: "key")

        #expect(ConnectionHTTPStub.requests.isEmpty)
        #expect(await connections.status("key") == .unverified)
    }

    @Test @MainActor func validatedSaveRecordsConnectedAndQuotaLocally() async throws {
        let session = ConnectionHTTPStub.serve(
            ConnectionHTTPResponse(body: Data(#"{"data":{"limit":10,"limit_remaining":9}}"#.utf8)),
            ConnectionHTTPResponse(body: Data(#"{"data":{"limit":10,"limit_remaining":0}}"#.utf8))
        )
        let keychain = FakeKeychain()
        let connections = AccountConnections(
            keychain: keychain,
            preferences: FakePreferences(),
            session: session,
            cli: FakeCLI()
        )

        try await connections.save("sk-or-valid", for: "key", validate: true)
        #expect(await connections.status("key") == .connected)

        try await connections.save("sk-or-quota", for: "key", validate: true)
        #expect(await connections.status("key") == .quota)
        #expect(keychain.value(service: "freefall", account: "OPENROUTER_API_KEY") == "sk-or-quota")
    }
}
