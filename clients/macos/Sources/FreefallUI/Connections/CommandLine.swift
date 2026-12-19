import Foundation

package struct CommandResult: Sendable, Equatable {
    package let exitCode: Int32
    package let standardOutput: Data
    package let standardError: Data

    package init(exitCode: Int32, standardOutput: Data, standardError: Data) {
        self.exitCode = exitCode
        self.standardOutput = standardOutput
        self.standardError = standardError
    }
}

package struct CommandInvocation: Sendable, Equatable {
    package let executable: String
    package let arguments: [String]
    package let environment: [String: String]
    package let timeoutInSeconds: TimeInterval

    package init(
        executable: String,
        arguments: [String],
        environment: [String: String],
        timeoutInSeconds: TimeInterval
    ) {
        self.executable = executable
        self.arguments = arguments
        self.environment = environment
        self.timeoutInSeconds = timeoutInSeconds
    }
}

package protocol CommandRunning: Sendable {
    /// Runs an absolute executable directly, without a shell, and returns its output.
    func run(_ invocation: CommandInvocation) async throws -> CommandResult
}
