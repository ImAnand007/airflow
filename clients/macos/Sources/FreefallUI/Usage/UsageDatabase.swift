import Foundation
import FreefallCore
import SQLite3
import FreefallProtocol

protocol UsageStorage: Sendable {
    func read(_ period: UsagePeriod) async throws -> UsageSummary
    func setEnabled(_ enabled: Bool) async throws
    func budget() async throws -> UsageBudget?
    func clear() async throws
}

enum UsageFailure: Error {
    case storage, schema
}

actor UsageDatabase: UsageStorage {
    private let url: URL
    private let calendar: Calendar
    private let now: @Sendable () -> Date

    init(url: URL = CoreLocator.support(FileManager.default.homeDirectoryForCurrentUser)
        .appending(path: "usage.sqlite3"), calendar: Calendar = .current, now: @escaping @Sendable () -> Date = Date.init) {
        self.url = url
        self.calendar = calendar
        self.now = now
    }

    func read(_ period: UsagePeriod) throws -> UsageSummary {
        guard FileManager.default.fileExists(atPath: url.path) else { return UsageSummary() }
        let database = try UsageConnection(url, writable: false)
        var summary = UsageSummary()
        let end = now()
        let start = period.start(ending: end, calendar: calendar)
        try database.execute("BEGIN")
        if try database.hasPreferences() {
            try database.rows("SELECT enabled FROM preferences WHERE id = 1") { row in
                summary.enabled = sqlite3_column_int(row, 0) == 1
            }
        }
        if try database.hasEvents() {
            try database.events(start: start, end: end) { summary.include($0, calendar: calendar) }
        }
        summary.verified = try database.verified(start: start, end: end)
        try database.execute("COMMIT")
        summary.finish()
        return summary
    }

    func budget() throws -> UsageBudget? {
        let policy = try IntelligencePolicy.read(from: url.deletingLastPathComponent().appending(path: "intelligence.json"))
        guard policy.limitCents > 0 else { return nil }
        var budget = UsageBudget(limit: Double(policy.limitCents) / 100, threshold: Double(policy.alertPercent) / 100)
        guard FileManager.default.fileExists(atPath: url.path) else { return budget }
        let database = try UsageConnection(url, writable: false)
        var gregorian = Calendar(identifier: .gregorian)
        gregorian.timeZone = calendar.timeZone
        let parts = gregorian.dateComponents([.month, .year], from: now())
        guard let month = parts.month, let year = parts.year else { throw UsageFailure.schema }
        try database.allowance(month: String(format: "%04d-%02d", year, month), budget: &budget)
        return budget
    }

    func setEnabled(_ enabled: Bool) throws {
        try prepareStorage()
        let database = try UsageConnection(url, writable: true)
        try database.execute("""
            CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)
            """)
        try database.execute(enabled
            ? "INSERT OR REPLACE INTO preferences (id, enabled) VALUES (1, 1)"
            : "INSERT OR REPLACE INTO preferences (id, enabled) VALUES (1, 0)")
    }

    func clear() throws {
        guard FileManager.default.fileExists(atPath: url.path) else { return }
        let database = try UsageConnection(url, writable: true)
        try database.execute("PRAGMA secure_delete = ON")
        try database.execute("BEGIN IMMEDIATE")
        if try database.hasEvents() { try database.execute("DELETE FROM events") }
        if try database.hasOutcomes() { try database.execute("DELETE FROM route_outcomes") }
        try database.execute("COMMIT")
    }

    private func prepareStorage() throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let descriptor = open(url.path, O_CREAT | O_EXCL | O_WRONLY | O_NOFOLLOW, 0o600)
        guard descriptor >= 0 else {
            if errno == EEXIST { return }
            throw UsageFailure.storage
        }
        close(descriptor)
    }
}

private final class UsageConnection {
    private let database: OpaquePointer

    init(_ url: URL, writable: Bool) throws {
        var handle: OpaquePointer?
        let mode = (writable ? SQLITE_OPEN_READWRITE : SQLITE_OPEN_READONLY) | SQLITE_OPEN_NOFOLLOW
        guard sqlite3_open_v2(url.path, &handle, mode, nil) == SQLITE_OK, let handle else {
            sqlite3_close(handle)
            throw UsageFailure.storage
        }
        database = handle
        sqlite3_busy_timeout(database, 1_000)
        try execute("PRAGMA trusted_schema = OFF")
    }

    deinit { sqlite3_close(database) }

    func allowance(month: String, budget: inout UsageBudget) throws {
        var found = false
        try rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='allowance'") { _ in found = true }
        guard found else { return }
        try rows("SELECT month, usd, pending, incomplete FROM allowance") { row in
            guard let date = sqlite3_column_text(row, 0), String(cString: date) == month else { return }
            let amount = sqlite3_column_double(row, 1)
            guard amount.isFinite && amount >= 0 else { throw UsageFailure.schema }
            budget.spent = amount
            budget.pending = sqlite3_column_int(row, 2) != 0
            budget.incomplete = sqlite3_column_int(row, 3) != 0
        }
    }

    func hasOutcomes() throws -> Bool {
        var found = false
        try rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='route_outcomes'") { _ in found = true }
        return found
    }

    func verified(start: Date, end: Date) throws -> [VerifiedRoute] {
        guard try hasOutcomes() else { return [] }
        let categories: [String: UsageLabel] = ["complex": .complex, "visual": .visual, "recovery": .recovery]
        var routes = [VerifiedRoute]()
        let query = """
            SELECT category, model, SUM(success), COUNT(*) FROM route_outcomes
            WHERE at >= ?1 AND at <= ?2 AND success IN (0,1) GROUP BY category, model ORDER BY category, model
            """
        try rows(query, parameters: [start.timeIntervalSince1970, end.timeIntervalSince1970]) { row in
            guard let name = sqlite3_column_text(row, 0), let identifier = sqlite3_column_text(row, 1),
                  let category = categories[String(cString: name)] else { return }
            let model = String(cString: identifier)
            guard Account.key.models.contains(model) else { return }
            routes.append(VerifiedRoute(category: category, model: model,
                                        succeeded: Int(sqlite3_column_int64(row, 2)),
                                        attempts: Int(sqlite3_column_int64(row, 3))))
        }
        return routes
    }

    func hasEvents() throws -> Bool {
        var found = false
        try rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'") { _ in found = true }
        return found
    }

    func hasPreferences() throws -> Bool {
        var found = false
        try rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='preferences'") { _ in found = true }
        return found
    }

    func events(start: Date, end: Date, visit: (UsageEvent) -> Void) throws {
        let query = """
            SELECT at, kind, provider, model, duration_ms, first_ms, input_tokens, output_tokens,
                   cached_tokens, reasoning_tokens, cost_usd, images, actions, audio_seconds, outcome
            FROM events WHERE at >= ?1 AND at <= ?2
            """
        try rows(query, parameters: [start.timeIntervalSince1970, end.timeIntervalSince1970]) { row in
            try Task.checkCancellation()
            visit(try UsageRow(row).event())
        }
    }

    func execute(_ sql: String) throws {
        guard sqlite3_exec(database, sql, nil, nil, nil) == SQLITE_OK else { throw UsageFailure.storage }
    }

    func rows(_ sql: String, parameters: [Double] = [], visit: (OpaquePointer) throws -> Void) throws {
        var query: OpaquePointer?
        guard sqlite3_prepare_v2(database, sql, -1, &query, nil) == SQLITE_OK, let query else {
            throw UsageFailure.schema
        }
        defer { sqlite3_finalize(query) }
        for (index, number) in parameters.enumerated() {
            guard sqlite3_bind_double(query, Int32(index + 1), number) == SQLITE_OK else { throw UsageFailure.schema }
        }
        var status = sqlite3_step(query)
        while status == SQLITE_ROW {
            try visit(query)
            status = sqlite3_step(query)
        }
        guard status == SQLITE_DONE else { throw UsageFailure.storage }
    }
}
