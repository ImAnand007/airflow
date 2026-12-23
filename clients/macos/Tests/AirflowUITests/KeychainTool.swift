import AirflowUI
import os
import Testing

/// The system's keychain tool with the statuses it answers in turn.
private final class FakeTool: Sendable {
    private let results: OSAllocatedUnfairLock<[SecurityToolResult]>
    private let calls = OSAllocatedUnfairLock<[[String]]>(initialState: [])

    init(_ results: SecurityToolResult...) { self.results = OSAllocatedUnfairLock(initialState: results) }

    var asked: [[String]] { calls.withLock { $0 } }

    @Sendable func run(_ arguments: [String]) -> SecurityToolResult {
        calls.withLock { $0.append(arguments) }
        return results.withLock { $0.removeFirst() }
    }
}

private let item = ["-s", "airflow", "-a", "GROQ_API_KEY"]

@Test func aKeyIsStoredByTheToolTheCoreReadsItWith() throws {
    let tool = FakeTool(SecurityToolResult(status: 44), SecurityToolResult(status: 0))

    try SecurityKeychain(run: tool.run).save(service: "airflow", account: "GROQ_API_KEY", value: "secret")

    #expect(tool.asked == [["delete-generic-password"] + item, ["add-generic-password", "-U"] + item + ["-w", "secret"]])
}

@Test func aKeyTheToolCannotStoreIsAFailure() {
    let refused = FakeTool(SecurityToolResult(status: 0), SecurityToolResult(status: 1))
    let locked = FakeTool(SecurityToolResult(status: 36))

    #expect(throws: ConnectionError.keychainFailure) {
        try SecurityKeychain(run: refused.run).save(service: "airflow", account: "GROQ_API_KEY", value: "secret")
    }
    #expect(throws: ConnectionError.keychainFailure) {
        try SecurityKeychain(run: locked.run).delete(service: "airflow", account: "GROQ_API_KEY")
    }
}

@Test func aStoredKeyIsReadWithoutItsLineBreakAndAMissingOneIsNone() {
    let found = SecurityKeychain(run: FakeTool(SecurityToolResult(status: 0, output: "secret\n")).run)
    let missing = SecurityKeychain(run: FakeTool(SecurityToolResult(status: 44)).run)

    #expect(found.read(service: "airflow", account: "GROQ_API_KEY") == "secret")
    #expect(missing.read(service: "airflow", account: "GROQ_API_KEY") == nil)
}
