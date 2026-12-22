import SwiftUI

/// The routes that solved the requests of the period, as shares of the total.
struct UsageBreakdown: View {
    let readings: UsageReadings
    let strings: Strings
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        SettingsSection(strings(UsageText.solved)) {
            SettingsCard {
                ForEach(UsageRoute.allCases, id: \.self) { route in
                    SettingsRow(strings.usage(.route(route)), compact: true,
                                last: route == UsageRoute.allCases.last) {
                        share(route)
                    }
                }
            }
        }
    }

    private func share(_ route: UsageRoute) -> some View {
        let reading = readings.share(route)

        return HStack(spacing: UsageMetrics.barGap) {
            Bar(fraction: reading.fraction, color: color(route))
            Text(reading.value).figtree(UsageMetrics.shareSize, .semibold).monospacedDigit()
                .frame(width: UsageMetrics.shareWidth, alignment: .trailing)
        }
    }

    private func color(_ route: UsageRoute) -> Color {
        switch route {
        case .rules: palette.ink
        case .local: UsageMetrics.localBar
        case .cloud: Design.accent
        }
    }
}

/// One route's share of the period as a filled bar.
private struct Bar: View {
    let fraction: Double
    let color: Color
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: UsageMetrics.barRadius)

        return ZStack(alignment: .leading) {
            shape.fill(Palette(scheme).shade.opacity(UsageMetrics.barTrack))
                .frame(width: UsageMetrics.barWidth, height: UsageMetrics.barHeight)
            shape.fill(color).frame(width: UsageMetrics.barWidth * fraction, height: UsageMetrics.barHeight)
        }
        .frame(width: UsageMetrics.barWidth, height: UsageMetrics.barHeight)
    }
}
