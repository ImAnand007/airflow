import Foundation
import FreefallUI

struct KeychainQuery: Hashable, Sendable {
    let service: String
    let account: String
}

struct KeychainMutation: Equatable, Sendable {
    let service: String
    let account: String
    let value: String?
}

final class FakeKeychain: KeychainStore, @unchecked Sendable {
    private let lock = NSLock()
    private var items: [String: String] = [:]
    private var reads: [KeychainQuery] = []
    private var saves: [KeychainMutation] = []
    private var deletes: [KeychainQuery] = []
    private var saveError: ConnectionError?
    private var deleteError: ConnectionError?

    init(items: [KeychainQuery: String] = [:]) {
        for (query, value) in items {
            self.items[Self.key(query)] = value
        }
    }

    var readLog: [KeychainQuery] { locked { reads } }
    var saveLog: [KeychainMutation] { locked { saves } }
    var deleteLog: [KeychainQuery] { locked { deletes } }

    func value(service: String, account: String) -> String? {
        locked { items[Self.key(KeychainQuery(service: service, account: account))] }
    }

    func setSaveError(_ error: ConnectionError?) {
        locked { saveError = error }
    }

    func setDeleteError(_ error: ConnectionError?) {
        locked { deleteError = error }
    }

    func read(service: String, account: String) -> String? {
        let query = KeychainQuery(service: service, account: account)

        return locked {
            reads.append(query)
            return items[Self.key(query)]
        }
    }

    func save(service: String, account: String, value: String) throws {
        let query = KeychainQuery(service: service, account: account)

        try locked {
            saves.append(KeychainMutation(service: service, account: account, value: value))
            if let saveError { throw saveError }
            items[Self.key(query)] = value
        }
    }

    func delete(service: String, account: String) throws {
        let query = KeychainQuery(service: service, account: account)

        try locked {
            deletes.append(query)
            if let deleteError { throw deleteError }
            items.removeValue(forKey: Self.key(query))
        }
    }

    private static func key(_ query: KeychainQuery) -> String {
        query.service + "|" + query.account
    }

    private func locked<T>(_ body: () throws -> T) rethrows -> T {
        lock.lock()
        defer { lock.unlock() }

        return try body()
    }
}

final class FakePreferences: ConnectionPreferences, @unchecked Sendable {
    private let lock = NSLock()
    private var booleans: [String: Bool] = [:]
    private var strings: [String: String] = [:]
    private var accessCount = 0

    var accesses: Int { locked { accessCount } }

    func setInitialBool(_ value: Bool, forKey key: String) {
        locked { booleans[key] = value }
    }

    func setInitialString(_ value: String, forKey key: String) {
        locked { strings[key] = value }
    }

    func bool(forKey key: String) -> Bool? {
        locked {
            accessCount += 1
            return booleans[key]
        }
    }

    func setBool(_ value: Bool?, forKey key: String) {
        locked {
            accessCount += 1
            booleans[key] = value
        }
    }

    func string(forKey key: String) -> String? {
        locked {
            accessCount += 1
            return strings[key]
        }
    }

    func setString(_ value: String?, forKey key: String) {
        locked {
            accessCount += 1
            strings[key] = value
        }
    }

    private func locked<T>(_ body: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }

        return body()
    }
}

struct ValidationCall: Equatable, Sendable {
    let connection: ConnectionID
    let key: String
}

final class FakeValidator: KeyValidating, @unchecked Sendable {
    private let lock = NSLock()
    private var outcome: KeyValidationOutcome
    private var log: [ValidationCall] = []

    init(_ outcome: KeyValidationOutcome = .valid) {
        self.outcome = outcome
    }

    var calls: [ValidationCall] { locked { log } }

    func setOutcome(_ outcome: KeyValidationOutcome) {
        locked { self.outcome = outcome }
    }

    func validate(_ key: String, for connection: ConnectionID) async -> KeyValidationOutcome {
        locked {
            log.append(ValidationCall(connection: connection, key: key))
            return outcome
        }
    }

    private func locked<T>(_ body: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }

        return body()
    }
}

struct CLICall: Equatable, Sendable {
    let action: String
    let connection: ConnectionID
}

final class FakeCLI: CLIConnections, @unchecked Sendable {
    private let lock = NSLock()
    private var installed: Bool
    private var state: ConnectionState
    private var postLoginState: ConnectionState?
    private var loginError: ConnectionError?
    private var log: [CLICall] = []

    init(
        installed: Bool = true,
        state: ConnectionState = .signedOut,
        postLoginState: ConnectionState? = nil,
        loginError: ConnectionError? = nil
    ) {
        self.installed = installed
        self.state = state
        self.postLoginState = postLoginState
        self.loginError = loginError
    }

    var calls: [CLICall] { locked { log } }

    func setState(_ state: ConnectionState) {
        locked { self.state = state }
    }

    func isInstalled(_ connection: ConnectionID) -> Bool {
        locked {
            log.append(CLICall(action: "installed", connection: connection))
            return installed
        }
    }

    func probe(_ connection: ConnectionID) async -> ConnectionState {
        locked {
            log.append(CLICall(action: "probe", connection: connection))
            return state
        }
    }

    func login(_ connection: ConnectionID) async throws {
        try locked {
            log.append(CLICall(action: "login", connection: connection))
            if let loginError { throw loginError }
            if let postLoginState { state = postLoginState }
        }
    }

    private func locked<T>(_ body: () throws -> T) rethrows -> T {
        lock.lock()
        defer { lock.unlock() }

        return try body()
    }
}

final class FakeLocator: BinaryLocating, @unchecked Sendable {
    private let lock = NSLock()
    private var paths: [String: String]
    private var log: [String] = []

    init(paths: [String: String]) {
        self.paths = paths
    }

    var calls: [String] { locked { log } }

    func locate(_ name: String) -> String? {
        locked {
            log.append(name)
            return paths[name]
        }
    }

    private func locked<T>(_ body: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }

        return body()
    }
}

final class FakeRunner: CommandRunning, @unchecked Sendable {
    private let lock = NSLock()
    private var outcomes: [Result<CommandResult, ConnectionError>]
    private var log: [CommandInvocation] = []

    init(results: [CommandResult]) {
        outcomes = results.map { .success($0) }
    }

    init(error: ConnectionError) {
        outcomes = [.failure(error)]
    }

    var calls: [CommandInvocation] { locked { log } }

    static func result(exit: Int32 = 0, stdout: String = "", stderr: String = "") -> CommandResult {
        CommandResult(
            exitCode: exit,
            standardOutput: Data(stdout.utf8),
            standardError: Data(stderr.utf8)
        )
    }

    func run(_ invocation: CommandInvocation) async throws -> CommandResult {
        let outcome: Result<CommandResult, ConnectionError> = locked {
            log.append(invocation)
            guard !outcomes.isEmpty else { return .failure(.commandFailed) }
            return outcomes.removeFirst()
        }

        return try outcome.get()
    }

    private func locked<T>(_ body: () -> T) -> T {
        lock.lock()
        defer { lock.unlock() }

        return body()
    }
}
