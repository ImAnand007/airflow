import AirflowProtocol
@testable import AirflowUI
import Foundation
import Testing

private let providersFile = URL(filePath: #filePath).deletingLastPathComponent()
    .appending(path: "../../../../data/providers.yaml")

/// The base address of one vendor, as data/providers.yaml writes it.
private func baseAddress(of vendor: String) throws -> String {
    let contents = try String(contentsOf: providersFile, encoding: .utf8)
    let entry = try #require(contents.components(separatedBy: "\n  \(vendor):\n").dropFirst().first)
    let line = try #require(entry.split(separator: "\n").first { $0.contains("base_url:") })

    return String(line).replacing("    base_url: ", with: "")
}

extension ConnectionValidationTests {
    @Test func aKeyIsCheckedWithTheFreeListingOfItsOwnProvider() async throws {
        for vendor in ["openai", "anthropic", "deepseek", "groq", "xai", "mistral", "together", "fireworks", "cerebras"] {
            let session = ConnectionHTTPStub.serve(ConnectionHTTPResponse(body: Data(#"{"data":[]}"#.utf8)))
            let connection = try #require(ConnectionID(rawValue: vendor))

            #expect(await MetadataKeyValidator(session: session).validate("secret", for: connection) == .valid)

            let request = try #require(ConnectionHTTPStub.requests.first)
            #expect(request.url?.absoluteString == (try baseAddress(of: vendor)) + "/models")
            #expect(request.httpMethod == "GET" && request.httpBody == nil)
            #expect(request.value(forHTTPHeaderField: vendor == "anthropic" ? "x-api-key" : "Authorization")?
                .hasSuffix("secret") == true)
        }
    }

    @Test func aRejectedKeyOfAnyProviderIsNotTakenForAGoodOne() async throws {
        for (vendor, status) in [("openai", 401), ("anthropic", 401), ("xai", 400), ("cerebras", 401), ("gemini", 403)] {
            let session = ConnectionHTTPStub.serve(ConnectionHTTPResponse(status: status))
            let connection = try #require(ConnectionID(rawValue: vendor))

            #expect(await MetadataKeyValidator(session: session).validate("secret", for: connection) == .invalid)
        }
    }

    /// A key limited to some endpoints is refused the listing with a 403 and can still reach a model.
    @Test @MainActor func aRestrictedKeyThatCannotListModelsIsKeptAndPutToUse() async throws {
        for vendor in ["openai", "cerebras"] {
            let keychain = FakeKeychain()
            let refusal = ConnectionHTTPResponse(status: 403, body: Data(#"{"error":"Missing scopes: api.model.read"}"#.utf8))
            let connections = AccountConnections(keychain: keychain, preferences: FakePreferences(),
                                                 session: ConnectionHTTPStub.serve(refusal), cli: FakeCLI(), validatesOnSave: true)

            let state = try await connections.save("restricted", for: vendor)

            #expect(state == .unverified && Account(vendor).isReady(state))
            #expect(keychain.value(service: "airflow", account: "\(vendor.uppercased())_API_KEY") == "restricted")
        }
    }

    @Test @MainActor func aProviderThatCannotCheckAKeyKeepsItWithoutARequest() async throws {
        let keychain = FakeKeychain()
        let connections = AccountConnections(keychain: keychain, preferences: FakePreferences(),
                                             session: ConnectionHTTPStub.serve(), cli: FakeCLI(), validatesOnSave: true)

        #expect(try await connections.save("secret", for: "nvidia") == .unverified)
        #expect(ConnectionHTTPStub.requests.isEmpty)
        #expect(keychain.value(service: "airflow", account: "NVIDIA_API_KEY") == "secret")
    }
}

@Test func onlyAStoredKeyIsPutToUseWithoutACheckThatPassed() {
    #expect(Account("openai").isReady(.connected) && Account.claude.isReady(.connected))
    #expect(Account("nvidia").isReady(.unverified) && !Account.claude.isReady(.unverified))
    for state in [ConnectionState.missing, .signedOut, .quota, .invalid, .failed] {
        #expect(!Account("openai").isReady(state))
    }
}

@Test func everyOfferedKeyHasAPageToGetItAndSaysWhetherItIsChecked() {
    for vendor in VendorRegistry.all where vendor.keyEnv != nil && vendor.name != "compatible" {
        let account = Account(vendor.account)

        #expect(account.requiresKey && account.resource != nil)
        #expect(account.canCheckKey == (vendor.name != "nvidia"))
    }
    #expect(!Account("ollama").requiresKey && !Account.claude.requiresKey)
}
