import Foundation
import SQLite3
import Testing
@testable import FreefallUI

@Suite struct UsageDatabaseTests {
    private let now = Date(timeIntervalSince1970: 1_800_000_000)

    private var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone.gmt
        return calendar
    }

    private func temporaryFile(_ check: (URL) async throws -> Void) async throws {
        let directory = URL(filePath: "/private/tmp").appending(path: UUID().uuidString)
        let filename = directory.appending(path: "usage.sqlite3")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try await check(filename)
        try FileManager.default.removeItem(at: directory)
    }

    private func seed(_ url: URL, sql: String) throws {
        var database: OpaquePointer?
        defer { sqlite3_close(database) }
        try #require(sqlite3_open(url.path, &database) == SQLITE_OK)
        try #require(sqlite3_exec(database, sql, nil, nil, nil) == SQLITE_OK)
    }

    private let schema = """
        CREATE TABLE events (at REAL NOT NULL, kind TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
            duration_ms REAL, first_ms REAL, input_tokens INTEGER, output_tokens INTEGER, cached_tokens INTEGER,
            reasoning_tokens INTEGER, cost_usd REAL, images INTEGER NOT NULL, actions INTEGER NOT NULL,
            audio_seconds REAL, outcome TEXT NOT NULL);
        """

    @Test func verifiedOutcomesAreGroupedAndClearedWithUsage() async throws {
        try await temporaryFile { url in
            try seed(url, sql: """
                CREATE TABLE route_outcomes (at REAL, category TEXT, model TEXT, success INTEGER);
                INSERT INTO route_outcomes VALUES
                    (\(now.timeIntervalSince1970), 'complex', 'openai/gpt-6.1-terra', 1),
                    (\(now.timeIntervalSince1970), 'complex', 'openai/gpt-6.1-terra', 0),
                    (\(now.timeIntervalSince1970), 'complex', 'unknown', 1);
                """)
            let store = UsageDatabase(url: url, calendar: calendar, now: { [now] in now })
            let report = try await store.read(.all)
            #expect(report.verified == [
                VerifiedRoute(category: .complex, model: "openai/gpt-6.1-terra", succeeded: 1, attempts: 2)
            ])
            try await store.clear()
            #expect(try await store.read(.all).verified.isEmpty)
        }
    }

    @Test func missingDatabaseRemainsAbsentUntilThePersonChangesRecording() async throws {
        try await temporaryFile { url in
            let store = UsageDatabase(url: url)
            let report = try await store.read(.all)
            #expect(report.enabled)
            #expect(report.groups.isEmpty)
            #expect(!FileManager.default.fileExists(atPath: url.path))
            try await store.setEnabled(false)
            let permissions = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int
            #expect(permissions == 0o600)
            let snapshot = try await UsageDatabase(url: url).read(.all)
            #expect(snapshot.enabled == false)
            #expect(snapshot.groups.isEmpty)
        }
    }

    @Test func filteringIncludesFirstDayAndExcludesTheFuture() async throws {
        try await temporaryFile { url in
            let boundary = UsagePeriod.week.start(ending: now, calendar: calendar).timeIntervalSince1970
            try seed(url, sql: schema + """
                INSERT INTO events (at, kind, provider, model, images, actions, outcome) VALUES
                    (\(boundary - 1), 'command', 'rules', '', 0, 1, 'ok'),
                    (\(boundary), 'command', 'local', '', 0, 1, 'ok'),
                    (\(now.timeIntervalSince1970), 'command', 'cloud', '', 0, 0, 'cancelled'),
                    (\(now.timeIntervalSince1970 + 1), 'command', 'cloud', '', 0, 1, 'ok');
                """)
            let store = UsageDatabase(url: url, calendar: calendar, now: { [now] in now })
            let week = try await store.read(.week)
            #expect(week.localFraction == 0.5)
            #expect(week.commands.cancelled == 1)
            #expect(week.commands.actions == 1)
            #expect(week.daily.count == 2)
            #expect(try await store.read(.today).commands.count == 1)
            #expect(try await store.read(.month).commands.count == 3)
            #expect(try await store.read(.all).commands.count == 3)
        }
    }

    @Test func clearingAllDatesLeavesRecordingAndOtherTablesIntact() async throws {
        try await temporaryFile { url in
            try seed(url, sql: schema + """
                CREATE TABLE other (id INTEGER PRIMARY KEY);
                INSERT INTO other VALUES (1);
                INSERT INTO events VALUES (100,'model','openrouter','m',43,20,10,8,5,0,0.015,1,0,NULL,'ok');
                INSERT INTO events VALUES (100,'speech','local','voice',20,NULL,NULL,NULL,NULL,NULL,NULL,0,0,5,'ok');
                """)
            let store = UsageDatabase(url: url)
            try await store.setEnabled(false)
            let report = try await store.read(.all)
            #expect(report.audio.sum == 5)
            #expect(report.charges.sum == 0.015)
            #expect(report.pictures == 1)
            #expect(report.commands.count == 0)
            #expect(report.localFraction == nil)

            try await store.clear()
            let cleared = try await store.read(.all)
            #expect(!cleared.enabled)
            #expect(cleared.groups.isEmpty)
            try seed(url, sql: "INSERT INTO other VALUES (2);")
            try await store.setEnabled(true)
            #expect(try await store.read(.all).enabled)
        }
    }

    @Test func monthlyAllowanceSurvivesClearingAndDoesNotCountThePreviousMonth() async throws {
        try await temporaryFile { url in
            let january = Date(timeIntervalSince1970: 1_800_000)
            let store = UsageDatabase(url: url, calendar: calendar, now: { january })
            let policy = url.deletingLastPathComponent().appending(path: "intelligence.json")
            #expect(try await store.budget() == nil)
            try IntelligencePolicy(limitCents: 500, alertPercent: 80).save(to: policy)
            #expect(try await store.budget()?.remaining == 5)

            try seed(url, sql: schema + """
                CREATE TABLE allowance (month TEXT PRIMARY KEY, usd REAL, pending INTEGER, incomplete INTEGER);
                INSERT INTO allowance VALUES ('1969-12', 10, 0, 0), ('1970-01', 4, 0, 0);
                """)
            try await store.setEnabled(false)
            try await store.clear()
            let budget = try #require(try await store.budget())
            #expect(budget.warned)
            #expect(budget.remaining == 1)
            #expect(!budget.incomplete)
            try seed(url, sql: "UPDATE allowance SET incomplete=1, pending=1, usd=5.2 WHERE month='1970-01';")
            let blocked = try #require(try await store.budget())
            #expect(blocked.incomplete)
            #expect(blocked.pending)
            #expect(blocked.remaining == 0)
        }
    }

    @Test func malformedNumbersDoNotBecomeValidCounts() async throws {
        try await temporaryFile { url in
            try seed(url, sql: schema + """
                INSERT INTO events VALUES (100,'model','local','test',42,12,-2,1,0,0,NULL,0,0,NULL,'ok');
                """)
            let store = UsageDatabase(url: url)
            await #expect(throws: UsageFailure.schema) { try await store.read(.all) }
        }
    }
}
