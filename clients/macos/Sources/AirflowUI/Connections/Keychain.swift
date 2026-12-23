import Foundation

package protocol KeychainStore: Sendable {
    /// Reads one password from a service and account, or returns nil when it is absent or unreadable.
    func read(service: String, account: String) -> String?

    /// Saves one password under a service and account, replacing an existing value.
    func save(service: String, account: String, value: String) throws

    /// Deletes one password from a service and account.
    func delete(service: String, account: String) throws
}

package enum KeychainServices: Sendable {
    package static let current = "airflow"
    package static let legacy = "che"
}

/// Keeps the keys through the system's own tool, the one the core reads them with. macOS lets only the program that
/// stored a password read it without asking, so a key this app stored by itself would stop the core at a system prompt.
package struct SecurityKeychain: KeychainStore, Sendable {
    package typealias Run = @Sendable ([String]) -> SecurityToolResult
    private static let itemNotFound: Int32 = 44
    private let run: Run

    package init(run: @escaping Run = SecurityTool.run) {
        self.run = run
    }

    package func read(service: String, account: String) -> String? {
        let found = run(["find-generic-password", "-s", service, "-a", account, "-w"])
        guard found.status == 0 else { return nil }

        let password = found.output.trimmingCharacters(in: .whitespacesAndNewlines)

        return password.isEmpty ? nil : password
    }

    /// An item another program stored keeps its owner when it is updated, so it is replaced instead.
    package func save(service: String, account: String, value: String) throws {
        try delete(service: service, account: account)
        let added = run(["add-generic-password", "-U", "-s", service, "-a", account, "-w", value])

        guard added.status == 0 else { throw ConnectionError.keychainFailure }
    }

    package func delete(service: String, account: String) throws {
        let deleted = run(["delete-generic-password", "-s", service, "-a", account])

        guard deleted.status == 0 || deleted.status == Self.itemNotFound else { throw ConnectionError.keychainFailure }
    }
}

package struct SecurityToolResult: Sendable {
    package let status: Int32
    package let output: String

    package init(status: Int32, output: String = "") {
        self.status = status
        self.output = output
    }
}

package enum SecurityTool {
    private static let path = "/usr/bin/security"
    private static let couldNotRun: Int32 = -1

    /// Runs the system's keychain tool once and gives its status and what it wrote.
    @Sendable package static func run(_ arguments: [String]) -> SecurityToolResult {
        let process = Process()
        let output = Pipe()
        process.executableURL = URL(filePath: path)
        process.arguments = arguments
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice

        do { try process.run() } catch { return SecurityToolResult(status: couldNotRun) }
        let written = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()

        return SecurityToolResult(status: process.terminationStatus, output: String(decoding: written, as: UTF8.self))
    }
}
