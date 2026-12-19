import Foundation

package protocol CLIConnections: Sendable {
    /// Whether the official CLI binary exists on this Mac.
    func isInstalled(_ connection: ConnectionID) -> Bool

    /// Reads the official CLI status and reports missing, signed out, connected or failed.
    func probe(_ connection: ConnectionID) async -> ConnectionState

    /// Runs the official interactive login flow for a user-triggered connection.
    func login(_ connection: ConnectionID) async throws
}

package struct NativeCLIConnections: CLIConnections, Sendable {
    private let locator: any BinaryLocating
    private let runner: any CommandRunning
    private let environment: [String: String]
    private let statusTimeoutInSeconds: TimeInterval
    private let loginTimeoutInSeconds: TimeInterval

    package init(
        locator: any BinaryLocating = SystemBinaryLocator(),
        runner: any CommandRunning = ProcessCommandRunner(),
        environment: [String: String] = ProcessInfo.processInfo.environment,
        statusTimeoutInSeconds: TimeInterval = 10,
        loginTimeoutInSeconds: TimeInterval = 300
    ) {
        self.locator = locator
        self.runner = runner
        self.environment = environment
        self.statusTimeoutInSeconds = statusTimeoutInSeconds
        self.loginTimeoutInSeconds = loginTimeoutInSeconds
    }

    package func isInstalled(_ connection: ConnectionID) -> Bool {
        guard let name = binaryName(for: connection) else { return false }

        return locator.locate(name) != nil
    }

    package func probe(_ connection: ConnectionID) async -> ConnectionState {
        guard let name = binaryName(for: connection), let executable = locator.locate(name) else {
            return .missing
        }
        let invocation = CommandInvocation(
            executable: executable,
            arguments: statusArguments(for: connection),
            environment: CommandEnvironment.child(from: environment),
            timeoutInSeconds: statusTimeoutInSeconds
        )

        let result: CommandResult

        do {
            result = try await runner.run(invocation)
        } catch {
            return .failed
        }

        switch connection {
        case .claude:
            return ClaudeStatusParser.parse(result)
        case .chatgpt:
            return CodexStatusParser.parse(result)
        case .key, .gemini, .vercel:
            return .failed
        }
    }

    package func login(_ connection: ConnectionID) async throws {
        guard let name = binaryName(for: connection), let executable = locator.locate(name) else {
            throw ConnectionError.notInstalled
        }
        let invocation = CommandInvocation(
            executable: executable,
            arguments: loginArguments(for: connection),
            environment: CommandEnvironment.child(from: environment),
            timeoutInSeconds: loginTimeoutInSeconds
        )

        let result: CommandResult

        do {
            result = try await runner.run(invocation)
        } catch let error as CancellationError {
            throw error
        } catch {
            throw ConnectionError.loginFailed
        }

        guard result.exitCode == 0 else { throw ConnectionError.loginFailed }
    }

    private func binaryName(for connection: ConnectionID) -> String? {
        switch connection {
        case .claude: "claude"
        case .chatgpt: "codex"
        case .key, .gemini, .vercel: nil
        }
    }

    private func statusArguments(for connection: ConnectionID) -> [String] {
        switch connection {
        case .claude: ["auth", "status"]
        case .chatgpt: ["login", "status"]
        case .key, .gemini, .vercel: []
        }
    }

    private func loginArguments(for connection: ConnectionID) -> [String] {
        switch connection {
        case .claude: ["auth", "login"]
        case .chatgpt: ["login"]
        case .key, .gemini, .vercel: []
        }
    }
}
