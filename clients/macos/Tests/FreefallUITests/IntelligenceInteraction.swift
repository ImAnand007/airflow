import AuthenticationServices
import Foundation
import FreefallProtocol
import SwiftUI
import Testing
@testable import FreefallUI

@MainActor
@Suite struct IntelligenceInteraction {
    @Test func listingAccountsDoesNotReadSecretsOrProbeSessions() async throws {
        let item = KeychainQuery(service: "che", account: "OPENROUTER_API_KEY")
        let keys = FakeKeychain(items: [item: "legacy"])
        let preferences = FakePreferences()
        preferences.setInitialString("quota", forKey: "connections.verification.key")
        let cli = FakeCLI(state: .connected)
        let validator = FakeValidator()
        let connections = AccountConnections(keychain: keys, preferences: preferences,
                                             validator: validator, cli: cli, validatesOnSave: true)
        for account in Account.gateways + Account.subscriptions {
            #expect(connections.summary(account.rawValue) == (account.requiresKey ? .missing : .unverified))
        }
        #expect(cli.calls.isEmpty)
        #expect(validator.calls.isEmpty)
        #expect(keys.readLog.isEmpty)
        let state = try await connections.save("  new-key\n", for: "key")
        #expect(state == .connected)
        #expect(connections.summary("key") == .connected)
        #expect(keys.readLog.isEmpty)
        #expect(keys.saveLog.first?.value == "new-key")
        try await connections.disconnect("key")
        #expect(connections.summary("key") == .missing)
        #expect(keys.readLog.isEmpty)
        #expect(keys.value(service: item.service, account: item.account) == "legacy")
    }

    @Test func localSwitchOnlyResumesAnExplicitlyChosenConnection() {
        let available: [Account: ConnectionState] = [.chatgpt: .connected, .claude: .connected, .key: .quota]
        #expect(IntelligencePolicy().resumable(in: available) == nil)
        #expect(IntelligencePolicy(primary: .key).resumable(in: available) == nil)
        #expect(IntelligencePolicy(primary: .claude).resumable(in: available) == .claude)
        #expect(IntelligencePolicy(primary: .gemini).resumable(in: available) == nil)
    }

    @Test func codexFromChatGPTIsPreferredOverNodeLaunchers() {
        let bundled = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
        let home = URL(filePath: "/Users/example")
        let bun = home.path + "/.bun/bin"
        let locator = SystemBinaryLocator(environment: ["PATH": bun], homeDirectory: home) {
            $0 == bundled || $0 == bun + "/codex"
        }
        #expect(locator.locate("codex") == bundled)
    }

    @Test func browserCancellationCanArriveOnABackgroundQueue() async {
        let cancelled = await withCheckedContinuation { continuation in
            let reply = SystemRouterWebAuthenticationSession.callback { result in
                guard case .failure(let error) = result else {
                    continuation.resume(returning: false)
                    return
                }
                continuation.resume(returning: error as? RouterAuthorizationError == .cancelled)
            }
            Task.detached {
                reply(nil, NSError(domain: ASWebAuthenticationSessionErrorDomain,
                                   code: ASWebAuthenticationSessionError.canceledLogin.rawValue))
            }
        }
        #expect(cancelled)
    }

    @Test func browserCodeUsesMatchingProofWithoutRedirectingToCustomScheme() async throws {
        let random = OpenRouterFakeRandom(outputs: [Data(repeating: 7, count: 32)])
        let transport = OpenRouterFakeTransport(statusCode: 200, body: Data(#"{"key":"fake"}"#.utf8))
        let grant = try RouterCodeGrant(random: random, transport: transport)
        #expect(grant.url.host == "openrouter.ai")
        #expect(grant.url.path == "/auth")
        #expect(openRouterQueryItem(grant.url, named: "callback_url") == nil)
        #expect(openRouterQueryItem(grant.url, named: "code_challenge_method") == "S256")
        #expect(try await grant.redeem(" code\n") == "fake")
        let request = try #require(await transport.requests.first)
        let payload = try JSONDecoder().decode([String: String].self, from: #require(request.httpBody))
        #expect(payload["code"] == "code")
        let verifier = try #require(payload["code_verifier"])
        #expect(!grant.url.absoluteString.contains(verifier))
        #expect(openRouterQueryItem(grant.url, named: "code_challenge") == RouterPKCE.challenge(for: verifier))
    }

    @Test func answersAreCenteredBesideTheCloseButton() {
        var bubble = Bubble(.answer("Hello"), strings: Strings(language: "en")) { _ in }
        bubble.dismiss = {}
        #expect(bubble.contentAlignment == .center)
    }

    @Test func eachProviderHasADistinctLogo() {
        let labels = (Account.gateways + Account.subscriptions).compactMap(\.logoName)
        #expect(Set(labels).count == 5)
        for name in labels {
            let file = Design.resources.appending(path: "Providers/\(name).png")
            #expect(FileManager.default.fileExists(atPath: file.path))
        }
    }
}
