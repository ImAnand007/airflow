import Charts
import SwiftUI

struct UsageOverview: View {
    let strings: Strings
    let summary: UsageSummary
    let period: UsagePeriod
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        if !summary.enabled {
            Label(strings.usage(.paused), systemImage: "pause.circle").foregroundStyle(palette.muted)
        }
        HStack(spacing: Design.Space.actions) {
            statistic(.commands, summary.commands.count.formatted())
            statistic(.onDevice, summary.localFraction?.formatted(.percent.precision(.fractionLength(0...1)))
                      ?? strings.usage(.unknown))
            statistic(.firstAction, strings.duration(summary.commands.first.median))
            statistic(.apiCost, strings.amount(summary.charges, of: summary.requests))
        }
        if summary.requests > 0 {
            Text(strings.usage(.costHint)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
        }
        if !summary.daily.isEmpty { activity }
        if !summary.models.isEmpty {
            Text(strings.usage(.models)).figtree(Design.TypeSize.lead, .semibold)
            ForEach(summary.models, id: \.self) { source in
                if let totals = summary.groups[source] {
                    UsageModel(strings: strings, source: source, totals: totals)
                }
            }
        }
    }

    private func statistic(_ title: UsageLabel, _ reading: String) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Text(strings.usage(title)).figtree(Design.TypeSize.caption, .medium)
                .foregroundStyle(palette.muted)
            Text(reading).figtree(Design.TypeSize.product, .semibold).monospacedDigit()
        }
        .lineLimit(1).minimumScaleFactor(0.6).frame(maxWidth: .infinity, alignment: .leading)
        .padding(Design.Space.group)
        .background(palette.paper.opacity(Design.Alpha.button), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private var activity: some View {
        VStack(alignment: .leading, spacing: Design.Space.group) {
            HStack {
                Text(strings.usage(.activity)).figtree(Design.TypeSize.lead, .semibold)
                Spacer()
                if let seconds = summary.audio.sum {
                    Label((seconds / 60).formatted(.number.precision(.fractionLength(0...2))) + " min",
                          systemImage: "waveform").accessibilityLabel(strings.usage(.speech))
                        .accessibilityValue((seconds / 60).formatted() + " min")
                }
            }
            chart
            HStack(spacing: Design.Space.control) {
                ForEach(UsageRoute.allCases, id: \.self) { route in
                    HStack(spacing: Design.Space.compact) {
                        Circle().fill(color(route)).frame(width: Design.Space.actions, height: Design.Space.actions)
                        Text(strings.usage(.route(route))).foregroundStyle(palette.muted)
                        Text(summary.count(route).formatted()).fontWeight(.semibold)
                    }.accessibilityElement(children: .combine)
                }
            }
            Divider()
            details
        }
        .figtree(Design.TypeSize.row).padding(Design.Space.section)
        .background(palette.shade.opacity(Design.Alpha.recessed), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private var details: some View {
        let commands = summary.commands
        return Grid(alignment: .leading, horizontalSpacing: Design.Space.group, verticalSpacing: Design.Space.actions) {
            GridRow {
                pair(.actions, commands.actions.formatted())
                pair(.images, summary.pictures.formatted())
                pair(.errors, commands.errors.formatted())
                pair(.cancelled, commands.cancelled.formatted())
            }
            GridRow {
                pair(.firstAction, strings.duration(commands.first.median), suffix: .median)
                pair(.firstAction, strings.duration(commands.first.p95), suffix: .p95)
                pair(.total, strings.duration(commands.duration.median), suffix: .median)
                pair(.total, strings.duration(commands.duration.p95), suffix: .p95)
            }
        }
    }

    private func pair(_ label: UsageLabel, _ reading: String, suffix: UsageLabel? = nil) -> some View {
        let title = strings.usage(label) + (suffix.map { " · " + strings.usage($0) } ?? "")
        return VStack(alignment: .leading, spacing: Design.Space.caption) {
            Text(title).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted).lineLimit(1).minimumScaleFactor(0.7)
            Text(reading).monospacedDigit().fontWeight(.medium)
        }.frame(maxWidth: .infinity, alignment: .leading).accessibilityElement(children: .combine)
    }

    private func color(_ route: UsageRoute) -> Color {
        switch route {
        case .rules: palette.dark ? Design.peach : Design.color(0xCC8650)
        case .local: palette.dark ? Design.lavender : Design.color(0x7664B8)
        case .cloud: palette.dark ? Design.rose : Design.color(0xB8436A)
        }
    }

    private var chart: some View {
        Chart(summary.daily.keys.sorted(), id: \.self) { day in
            ForEach(UsageRoute.allCases, id: \.self) { route in
                BarMark(
                    x: .value(strings.usage(.dates), day, unit: .day),
                    y: .value(strings.usage(.route(route)), summary.daily[day]?[route] ?? 0),
                    width: period == .today ? .fixed(Design.compactButton) : .ratio(0.7)
                )
                .foregroundStyle(color(route))
            }
        }
        .chartXScale(domain: interval)
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: period == .today ? 1 : 6)) { mark in
                AxisValueLabel(format: .dateTime.month(.abbreviated).day())
            }
        }
        .chartYAxis { AxisMarks(position: .leading, values: .automatic(desiredCount: 3)) }
        .frame(height: Design.introHeight * 0.6)
    }

    private var interval: ClosedRange<Date> {
        let calendar = Calendar.current
        let now = Date()
        let start = period == .all ? summary.daily.keys.min() ?? now : period.start(ending: now, calendar: calendar)
        let tomorrow = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now)) ?? now
        return min(start, now)...tomorrow
    }
}
