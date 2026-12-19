import Foundation
import SQLite3

struct UsageRow {
    private let row: OpaquePointer

    init(_ row: OpaquePointer) { self.row = row }

    func event() throws -> UsageEvent {
        guard let timestamp = try number(0), let kind = try UsageSource.Kind(rawValue: text(1)),
              let outcome = try UsageEvent.Outcome(rawValue: text(14)) else { throw UsageFailure.schema }
        let source = try UsageSource(kind: kind, provider: text(2), model: text(3))
        if kind == .command && (!source.model.isEmpty || UsageRoute(rawValue: source.provider) == nil) {
            throw UsageFailure.schema
        }
        return try UsageEvent(date: Date(timeIntervalSince1970: timestamp), source: source, outcome: outcome,
                              duration: number(4), first: number(5), input: count(6), output: count(7),
                              cached: count(8), reasoning: count(9), cost: number(10), images: count(11) ?? 0,
                              actions: count(12) ?? 0, seconds: number(13))
    }

    private func text(_ column: Int32) throws -> String {
        guard sqlite3_column_type(row, column) == SQLITE_TEXT, sqlite3_column_bytes(row, column) <= 256,
              let bytes = sqlite3_column_text(row, column) else { throw UsageFailure.schema }
        let label = String(cString: bytes)
        guard label.rangeOfCharacter(from: .controlCharacters) == nil else { throw UsageFailure.schema }
        return label
    }

    private func number(_ column: Int32) throws -> Double? {
        let type = sqlite3_column_type(row, column)
        if type == SQLITE_NULL { return nil }
        let number = sqlite3_column_double(row, column)
        guard type == SQLITE_FLOAT || type == SQLITE_INTEGER, number.isFinite, number >= 0 else {
            throw UsageFailure.schema
        }
        return number
    }

    private func count(_ column: Int32) throws -> Int? {
        guard let number = try number(column) else { return nil }
        guard let count = Int32(exactly: number) else { throw UsageFailure.schema }
        return Int(count)
    }
}
