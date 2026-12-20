import FreefallProtocol
import SwiftUI
import UniformTypeIdentifiers

/// The metrics of one period recorded on this Mac, with its controls.
struct UsageSettings: View {
    let guide: Guide
    var database: any UsageStorage = UsageDatabase()
    @State private var period = UsagePeriod.week
    @State private var summary: UsageSummary?
    @State private var confirming = false
    @State private var exporting = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }
    private var readings: UsageReadings {
        UsageReadings(summary: summary ?? sampleSummary ?? UsageSummary(), spanish: strings.spanish)
    }

    private var sampleSummary: UsageSummary? {
        snapshot ? UsageSample.numbers?.summary : nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: UsageMetrics.pageGap) {
            periodStrip
            UsageTiles(readings: readings, period: period, strings: strings)
            UsageBreakdown(readings: readings, strings: strings)
            actions
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .task(id: period) { await load() }
        .confirmationDialog(strings.usage(.confirm), isPresented: $confirming, titleVisibility: .visible) {
            Button(strings.usage(.clear), role: .destructive) { Task { await clear() } }
            Button(strings.usage(.cancel), role: .cancel) {}
        }
    }

    private var periodStrip: some View {
        HStack(spacing: 0) {
            Spacer(minLength: 0)
            UsagePeriodStrip(label: strings.usage(.dates),
                             options: UsagePeriod.allCases.map { ($0, strings.usage(.period($0))) },
                             selection: period) { period = $0 }
        }
    }

    private var actions: some View {
        HStack(spacing: UsageMetrics.actionsGap) {
            Button(strings.usage(.export)) { exporting = true }.buttonStyle(SoftButton())
            Button(strings.usage(.clear)) { confirming = true }.buttonStyle(SoftButton())
            Spacer(minLength: 0)
            Text(strings.usage(.enabled)).figtree(UsageMetrics.metricsSize).foregroundStyle(palette.muted)
            Flip(on: metrics, label: strings.usage(.enabled)) {
                Task { await guide.select(Changes(\.metrics, !metrics)) }
            }
        }
        .fileExporter(isPresented: $exporting, document: UsageExport(summary: summary ?? UsageSummary(), period: period),
                      contentType: .commaSeparatedText, defaultFilename: "Freefall-\(period.rawValue).csv") { _ in }
    }

    private var metrics: Bool { guide.status.settings?.metrics ?? true }

    private func load() async {
        guard !snapshot else { return }
        let selection = period
        let next = try? await database.read(selection)
        guard selection == period else { return }
        summary = next
    }

    private func clear() async {
        try? await database.clear()
        await load()
    }
}
