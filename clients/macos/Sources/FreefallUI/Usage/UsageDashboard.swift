import SwiftUI

struct UsageDashboard: View {
    let strings: Strings
    var database: any UsageStorage = UsageDatabase()
    @State private var period = UsagePeriod.month
    @State private var summary: UsageSummary?
    @State private var loading = true
    @State private var confirming = false
    @State private var revision = 0
    @State private var exporting = false
    @State private var exportFailed = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.group) {
            toolbar
            if let summary {
                ScrollView {
                    VStack(alignment: .leading, spacing: Design.Space.group) {
                        BudgetNotice(strings: strings, database: database).id(revision)
                        if summary.groups.isEmpty { empty(summary) }
                        else { UsageOverview(strings: strings, summary: summary, period: period) }
                        VerifiedResults(strings: strings, routes: summary.verified)
                        controls(summary)
                    }
                    .padding(.trailing, Design.Space.detail)
                }
            } else if loading {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                Text(strings.usage(.failed)).foregroundStyle(palette.failure)
            }
        }
        .task(id: period) {
            guard !snapshot else { return }
            await refresh()
        }
        .confirmationDialog(strings.usage(.confirm), isPresented: $confirming, titleVisibility: .visible) {
            Button(strings.usage(.clear), role: .destructive) { Task { await refresh(.clear) } }
            Button(strings.usage(.cancel), role: .cancel) {}
        }
    }

    private var toolbar: some View {
        HStack(spacing: Design.Space.group) {
            Picker(strings.usage(.dates), selection: $period) {
                ForEach(UsagePeriod.allCases, id: \.self) { range in Text(strings.usage(.period(range))).tag(range) }
            }.labelsHidden().pickerStyle(.segmented)
            Spacer()
            Button { Task { await refresh() } } label: {
                Label(strings.usage(.refresh), systemImage: "arrow.clockwise")
            }.buttonStyle(Press(height: Design.chipHeight))
        }.disabled(loading)
    }

    private func empty(_ report: UsageSummary) -> some View {
        VStack(spacing: Design.Space.actions) {
            Image(systemName: "chart.bar").font(.title).foregroundStyle(Design.accent)
            Text(strings.usage(.empty)).figtree(Design.TypeSize.lead, .semibold)
            Text(strings.usage(report.enabled ? .emptyHint : .paused))
                .figtree(Design.TypeSize.row).foregroundStyle(palette.muted)
        }
        .frame(maxWidth: .infinity).padding(.vertical, Design.Space.top)
        .background(palette.shade.opacity(Design.Alpha.recessed), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private func controls(_ report: UsageSummary) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.inline) {
            Divider()
            SettingRow(title: strings.usage(.enabled), hint: strings.usage(.privacy)) {
                Toggle(strings.usage(.enabled), isOn: Binding(
                    get: { report.enabled }, set: { enabled in Task { await refresh(.record(enabled)) } }
                )).labelsHidden().toggleStyle(.switch).tint(Design.accent)
            }
            HStack {
                Button(strings.usage(.export)) { exporting = true }.disabled(report.groups.isEmpty)
                Spacer()
                Button(strings.usage(.clear)) { confirming = true }.foregroundStyle(palette.failure)
            }.buttonStyle(Press(height: Design.chipHeight))
            if exportFailed { Text(strings.usage(.exportFailed)).foregroundStyle(palette.failure) }
        }
        .disabled(loading)
        .fileExporter(isPresented: $exporting, document: UsageExport(summary: report, period: period),
                      contentType: .commaSeparatedText, defaultFilename: "Freefall-\(period.rawValue).csv") { outcome in
            if case .failure = outcome { exportFailed = true } else { exportFailed = false }
        }
    }

    private enum Change { case reload, clear, record(Bool) }

    private func refresh(_ change: Change = .reload) async {
        loading = true
        exportFailed = false
        let selection = period
        defer { if selection == period { loading = false } }
        do {
            switch change {
            case .clear: try await database.clear()
            case .record(let enabled): try await database.setEnabled(enabled)
            case .reload: break
            }
            let next = try await database.read(selection)
            if selection == period && !Task.isCancelled {
                summary = next
                revision += 1
            }
        } catch {
            if selection == period && !Task.isCancelled { summary = nil }
        }
    }
}
