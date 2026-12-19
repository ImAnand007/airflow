import SwiftUI
import UniformTypeIdentifiers

struct UsageExport: FileDocument {
    static let readableContentTypes: [UTType] = [.commaSeparatedText]
    let csv: String

    init(summary: UsageSummary, period: UsagePeriod) {
        let header = [
            "period", "kind", "provider", "model", "count", "errors", "interrupted", "actions", "images",
            "audio_seconds", "first_median_ms", "first_p95_ms", "duration_median_ms", "duration_p95_ms",
            "input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "api_usd", "api_cost_type",
            "calls_with_cost", "calls_with_input", "calls_with_output", "calls_with_cache", "calls_with_reasoning"
        ]
        let rows = summary.groups.map { source, totals in
            [period.rawValue] + Self.fields(source, totals: totals)
        }.map { $0.joined(separator: ",") }.sorted()
        csv = ([header.joined(separator: ",")] + rows).joined(separator: "\r\n") + "\r\n"
    }

    init(configuration: ReadConfiguration) throws {
        guard let bytes = configuration.file.regularFileContents, let csv = String(data: bytes, encoding: .utf8) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        self.csv = csv
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: Data(csv.utf8))
    }

    private static func fields(_ source: UsageSource, totals: UsageTotals) -> [String] {
        let identity = [source.kind.rawValue, quote(source.provider), quote(source.model)]
        let counts = [totals.count, totals.errors, totals.cancelled, totals.actions, totals.images].map(String.init)
        let times = [totals.seconds.sum, totals.first.median, totals.first.p95,
                     totals.duration.median, totals.duration.p95].map { $0.map { String($0) } ?? "" }
        let tokens = [totals.input, totals.output, totals.cached, totals.reasoning]
        let cost = source.billed ? totals.cost.sum.map { String($0) } ?? "" : ""
        let costType = cost.isEmpty ? "" : source.provider == "openrouter" ? "reported" : "estimated"
        let charges = [cost, costType, String(totals.cost.count)]
        return identity + counts + times + tokens.map { $0.sum.map(String.init) ?? "" } + charges
            + tokens.map { String($0.count) }
    }

    private static func quote(_ text: String) -> String {
        let first = text.trimmingCharacters(in: .whitespacesAndNewlines).first
        let prefix = first.map { "=+-@".contains($0) } == true ? "'" : ""
        return "\"" + prefix + text.replacingOccurrences(of: "\"", with: "\"\"") + "\""
    }
}
