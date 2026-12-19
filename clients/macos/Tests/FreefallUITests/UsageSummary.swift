import Foundation
import Testing
@testable import FreefallUI

@Suite struct UsageSummaryTests {
    @Test func unknownCostsAreNotSummedAsZeroAndSubscriptionsAreNotBilled() throws {
        let hosted = UsageSource(kind: .model, provider: "vercel", model: "test")
        let subscription = UsageSource(kind: .model, provider: "chatgpt", model: "test")
        var summary = UsageSummary()
        summary.include(UsageEvent(date: .now, source: hosted, outcome: .quota), calendar: .current)
        #expect(summary.charges.sum == nil)
        summary.include(UsageEvent(date: .now, source: hosted, outcome: .ok, input: 10, cost: 0.03), calendar: .current)
        summary.include(UsageEvent(date: .now, source: subscription, outcome: .ok, cost: 1), calendar: .current)
        summary.finish()
        let totals = try #require(summary.groups[hosted])
        #expect(summary.models.count == 2)
        #expect(summary.requests == 2)
        #expect(summary.charges.count == 1)
        #expect(summary.charges.sum == 0.03)
        #expect(totals.errors == 1)
        #expect(totals.cached.sum == nil)
        let spanish = Strings(language: "es")
        #expect(spanish.amount(summary.charges, of: summary.requests).contains("Parcial"))
        #expect(spanish.tokens(totals.input, of: totals.count).contains("Parcial"))
    }

    @Test func medianAndNearestRankExcludeUnmeasuredDurations() {
        var latency = UsageLatency()
        latency.include(nil)
        for number in (1...20).reversed() { latency.include(Double(number)) }
        latency.finish()
        #expect(latency.median == 10.5)
        #expect(latency.p95 == 19)
    }

    @Test func csvExportsAggregatesOnlyAndEscapesSpreadsheetFormulas() {
        let model = UsageSource(kind: .model, provider: "gemini", model: "=a,\"b")
        let event = UsageEvent(date: .now, source: model, outcome: .ok, input: 4, cost: 0.025)
        var summary = UsageSummary()
        summary.include(event, calendar: .current)
        summary.include(event, calendar: .current)
        summary.finish()
        let document = UsageExport(summary: summary, period: .month)
        #expect(document.csv.contains("\"'=a,\"\"b\""))
        #expect(document.csv.contains(",8,,,,0.05,estimated,2,2,0,0,0"))
        #expect(document.csv.split(whereSeparator: \.isNewline).count == 2)
    }
}
