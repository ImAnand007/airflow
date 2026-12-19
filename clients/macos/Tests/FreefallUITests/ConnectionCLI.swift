import Foundation
import FreefallUI
import Testing

@MainActor
@Suite struct ConnectionCLITests {
    private let environment = [
        "PATH": "/custom/bin",
        "HOME": "/Users/example",
        "KEEP_ME": "yes",
        "OPENROUTER_API_KEY": "or-secret",
        "GEMINI_API_KEY": "gemini-secret",
        "AI_GATEWAY_API_KEY": "gateway-secret",
        "ANTHROPIC_API_KEY": "anthropic-secret",
        "OPENAI_API_KEY": "openai-secret",
        "CLAUDE_CODE_OAUTH_TOKEN": "oauth-secret",
    ]

    @Test func claudeSubscriptionUsesOfficialJsonStatus() async {
        let runner = FakeRunner(results: [FakeRunner.result(stdout: claudeSubscription)])
        let connections = makeNativeConnections(binary: "claude", runner: runner)

        let state = await connections.status("claude")

        #expect(state == .connected)
        let call = runner.calls.first
        #expect(call?.executable == "/opt/homebrew/bin/claude")
        #expect(call?.arguments == ["auth", "status"])
        assertSafeEnvironment(call?.environment)
    }

    @Test func expiredClaudeSubscriptionNeedsAnotherLogin() async {
        let expired = #"{"loggedIn":true,"authMethod":"claude.ai","loginExpiresAt":"2001-01-01T00:00:00.000Z"}"#
        let runner = FakeRunner(results: [FakeRunner.result(stdout: expired)])
        #expect(await makeNativeConnections(binary: "claude", runner: runner).status("claude") == .signedOut)
    }

    @Test func claudeAPIKeySignInDoesNotCountAsSubscription() async {
        let apiKeyRunner = FakeRunner(results: [FakeRunner.result(stdout: #"{"loggedIn":true,"authMethod":"api_key"}"#)])
        #expect(await makeNativeConnections(binary: "claude", runner: apiKeyRunner).status("claude") == .signedOut)

        let loggedOutRunner = FakeRunner(results: [FakeRunner.result(stdout: #"{"loggedIn":false,"authMethod":"none"}"#)])
        #expect(await makeNativeConnections(binary: "claude", runner: loggedOutRunner).status("claude") == .signedOut)
    }

    @Test func claudeUnknownSessionIsUnverifiedAndFailureIsFailed() async {
        let unknownRunner = FakeRunner(results: [FakeRunner.result(stdout: #"{"loggedIn":true,"authMethod":"mystery"}"#)])
        #expect(await makeNativeConnections(binary: "claude", runner: unknownRunner).status("claude") == .unverified)

        let malformedRunner = FakeRunner(results: [FakeRunner.result(exit: 1, stdout: "broken")])
        #expect(await makeNativeConnections(binary: "claude", runner: malformedRunner).status("claude") == .failed)

        let failedExitRunner = FakeRunner(results: [FakeRunner.result(exit: 1, stdout: claudeSubscription)])
        #expect(await makeNativeConnections(binary: "claude", runner: failedExitRunner).status("claude") == .failed)
    }

    @Test func codexSubscriptionStatusIsDistinguishedFromAPIKeysAndLoggedOut() async {
        let cases: [(String, Int32, ConnectionState)] = [
            ("Logged in using ChatGPT\n", 0, .connected),
            ("Logged in using an API key\n", 0, .signedOut),
            ("Logged in with API key\n", 0, .signedOut),
            ("Not logged in\n", 1, .signedOut),
            ("Logged in somehow\n", 0, .unverified),
            ("unknown output\n", 0, .failed),
            ("Logged in using ChatGPT\n", 1, .failed),
        ]

        for (stdout, exit, expected) in cases {
            let runner = FakeRunner(results: [FakeRunner.result(exit: exit, stdout: stdout)])
            let connections = makeNativeConnections(binary: "codex", runner: runner)
            let state = await connections.status("chatgpt")

            #expect(state == expected)
            let call = runner.calls.first
            #expect(call?.executable == "/opt/homebrew/bin/codex")
            #expect(call?.arguments == ["login", "status"])
            assertSafeEnvironment(call?.environment)
        }
    }

    @Test func missingBinaryIsMissingAndRunsNoCommand() async {
        let runner = FakeRunner(results: [FakeRunner.result(stdout: claudeSubscription)])
        let locator = FakeLocator(paths: [:])
        let cli = NativeCLIConnections(locator: locator, runner: runner, environment: environment)
        let connections = AccountConnections(
            keychain: FakeKeychain(),
            preferences: FakePreferences(),
            validator: FakeValidator(),
            cli: cli
        )

        #expect(await connections.status("claude") == .missing)
        #expect(await connections.status("chatgpt") == .missing)
        #expect(runner.calls.isEmpty)
        #expect(locator.calls == ["claude", "codex"])
    }

    @Test func claudeLoginRunsOfficialFlowBeforeBindingTheSubscription() async throws {
        let runner = FakeRunner(results: [
            FakeRunner.result(stdout: "Opening browser"),
            FakeRunner.result(stdout: claudeSubscription),
            FakeRunner.result(stdout: claudeSubscription),
        ])
        let connections = makeNativeConnections(binary: "claude", runner: runner)

        try await connections.login("claude")

        #expect(runner.calls.count == 2)
        #expect(runner.calls[0].arguments == ["auth", "login"])
        #expect(runner.calls[1].arguments == ["auth", "status"])
        for call in runner.calls {
            #expect(call.executable == "/opt/homebrew/bin/claude")
            #expect(!call.arguments.contains(where: { $0.contains("secret") }))
            assertSafeEnvironment(call.environment)
        }
        #expect(await connections.status("claude") == .connected)
    }

    @Test func codexLoginRunsOfficialFlowAndRequiresAChatGPTSubscription() async throws {
        let runner = FakeRunner(results: [
            FakeRunner.result(stdout: "Opening browser"),
            FakeRunner.result(stdout: "Logged in using ChatGPT\n"),
        ])
        let connections = makeNativeConnections(binary: "codex", runner: runner)

        try await connections.login("chatgpt")

        #expect(runner.calls.map(\.arguments) == [["login"], ["login", "status"]])
        #expect(runner.calls.allSatisfy { $0.executable == "/opt/homebrew/bin/codex" })
    }

    @Test func loginWithOnlyAPIKeySessionFailsAndDoesNotBind() async {
        let cli = FakeCLI(installed: true, state: .connected, postLoginState: .signedOut)
        let connections = makeConnections(cli: cli)

        await expectConnectionError(.notSignedIn) {
            try await connections.login("claude")
        }

        #expect(await connections.status("claude") == .signedOut)
        #expect(cli.calls.contains(CLICall(action: "login", connection: .claude)))
    }

    @Test func loginFailuresAndUnsupportedConnectionsAreRefused() async {
        let failedRunner = FakeRunner(results: [FakeRunner.result(exit: 1, stderr: "cancelled")])
        let failed = makeNativeConnections(binary: "claude", runner: failedRunner)
        await expectConnectionError(.loginFailed) {
            try await failed.login("claude")
        }

        let missing = makeConnections(cli: FakeCLI(installed: false))
        await expectConnectionError(.notInstalled) {
            try await missing.login("claude")
        }

        let unsupported = makeConnections(cli: FakeCLI(installed: true, state: .connected))
        await expectConnectionError(.unsupportedOperation) {
            try await unsupported.login("key")
        }
        await expectConnectionError(.unsupportedOperation) {
            try await unsupported.login("gemini")
        }
        await expectConnectionError(.unknownConnection) {
            try await unsupported.login("github")
        }
    }

    @Test func disconnectNeverLogsOutGloballyAndOnlyClearsTheLocalBinding() async throws {
        let cli = FakeCLI(installed: true, state: .connected, postLoginState: .connected)
        let connections = makeConnections(cli: cli)
        #expect(await connections.status("claude") == .connected)

        try await connections.disconnect("claude")

        #expect(await connections.status("claude") == .signedOut)
        #expect(cli.calls.filter { $0.action == "login" }.isEmpty)
        #expect(cli.calls.filter { $0.action == "probe" }.count == 1)

        try await connections.login("claude")
        #expect(await connections.status("claude") == .connected)
        #expect(cli.calls.filter { $0.action == "login" }.count == 1)
    }

    @Test func nativeDisconnectRunsNoCommandAtAll() async throws {
        let runner = FakeRunner(results: [FakeRunner.result(stdout: claudeSubscription)])
        let connections = makeNativeConnections(binary: "claude", runner: runner)

        try await connections.disconnect("claude")

        #expect(runner.calls.isEmpty)
        #expect(await connections.status("claude") == .signedOut)
        #expect(runner.calls.isEmpty)
    }

    @Test func installedButDisconnectedCLIStillReportsMissingBinaryVsSignedOut() async {
        let missing = makeConnections(cli: FakeCLI(installed: false, state: .connected))
        #expect(await missing.status("claude") == .missing)

        let cli = FakeCLI(installed: true, state: .signedOut)
        let connections = makeConnections(cli: cli)
        #expect(await connections.status("claude") == .signedOut)
    }

    @Test func binarySearchPathIncludesKnownMacFoldersAndSkipsRelativeEntries() {
        let directories = SystemBinaryLocator.searchDirectories(
            environment: ["PATH": "/custom/bin:relative/bin:/usr/local/bin"],
            homeDirectory: URL(fileURLWithPath: "/Users/example")
        )

        #expect(directories.first == "/custom/bin")
        #expect(directories.contains("/opt/homebrew/bin"))
        #expect(directories.contains("/usr/local/bin"))
        #expect(directories.contains("/Users/example/.local/bin"))
        #expect(directories.contains("/Users/example/.bun/bin"))
        #expect(!directories.contains("relative/bin"))
        #expect(directories.filter { $0 == "/usr/local/bin" }.count == 1)
    }

    @Test func childEnvironmentAugmentsPathAndRemovesProviderSecrets() {
        let child = CommandEnvironment.child(from: environment)
        let path = child["PATH"]?.split(separator: ":").map(String.init) ?? []

        #expect(child["KEEP_ME"] == "yes")
        #expect(path.contains("/custom/bin"))
        #expect(path.contains("/opt/homebrew/bin"))
        #expect(path.contains("/usr/local/bin"))
        #expect(path.contains("/Users/example/.local/bin"))
        for secret in [
            "OPENROUTER_API_KEY", "GEMINI_API_KEY", "AI_GATEWAY_API_KEY",
            "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN",
        ] {
            #expect(child[secret] == nil)
        }
    }

    @Test func processRunnerRejectsRelativeExecutables() async {
        let runner = ProcessCommandRunner()
        let invocation = CommandInvocation(
            executable: "claude",
            arguments: ["auth", "status"],
            environment: environment,
            timeoutInSeconds: 1
        )

        await expectConnectionError(.commandFailed) {
            _ = try await runner.run(invocation)
        }
    }

    private var claudeSubscription: String {
        #"{"loggedIn":true,"authMethod":"claude.ai","subscriptionType":"max"}"#
    }

    private func makeConnections(cli: FakeCLI) -> AccountConnections {
        AccountConnections(
            keychain: FakeKeychain(),
            preferences: FakePreferences(),
            validator: FakeValidator(),
            cli: cli
        )
    }

    private func makeNativeConnections(binary: String, runner: FakeRunner) -> AccountConnections {
        let locator = FakeLocator(paths: [binary: "/opt/homebrew/bin/\(binary)"])
        let cli = NativeCLIConnections(locator: locator, runner: runner, environment: environment)

        return AccountConnections(
            keychain: FakeKeychain(),
            preferences: FakePreferences(),
            validator: FakeValidator(),
            cli: cli
        )
    }

    private func assertSafeEnvironment(_ environment: [String: String]?) {
        guard let environment else {
            Issue.record("Missing child environment")
            return
        }

        let path = environment["PATH"] ?? ""
        #expect(path.contains("/custom/bin"))
        #expect(path.contains("/opt/homebrew/bin"))
        #expect(path.contains("/usr/local/bin"))
        #expect(path.contains("/Users/example/.local/bin"))
        #expect(environment["KEEP_ME"] == "yes")
        #expect(environment["OPENROUTER_API_KEY"] == nil)
        #expect(environment["ANTHROPIC_API_KEY"] == nil)
        #expect(environment["OPENAI_API_KEY"] == nil)
        #expect(environment["CLAUDE_CODE_OAUTH_TOKEN"] == nil)
    }
}
