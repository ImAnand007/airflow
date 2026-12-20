import SwiftUI

/// The four numbers of one period: commands, first action, cloud tasks and spend.
struct UsageTiles: View {
    let readings: UsageReadings
    let period: UsagePeriod
    let strings: Strings
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        Grid(horizontalSpacing: UsageMetrics.tileGap, verticalSpacing: UsageMetrics.tileGap) {
            GridRow {
                tile(strings.usage(.commands), readings.commands, strings(UsageText.period(period)))
                tile(strings(UsageText.firstAction), readings.firstAction, strings(UsageText.firstActionCaption))
                tile(strings(UsageText.cloudTask), readings.cloudTask, strings(UsageText.cloudTaskCaption))
                tile(strings(UsageText.spend), readings.spend, strings(UsageText.spendCaption))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func tile(_ label: String, _ value: String, _ caption: String) -> some View {
        let shape = RoundedRectangle(cornerRadius: UsageMetrics.tileRadius)

        return VStack(alignment: .leading, spacing: 0) {
            Text(label).figtree(UsageMetrics.tileLabel).foregroundStyle(palette.muted).lineLimit(1)
            Text(value).figtree(UsageMetrics.tileValue, .semibold)
                .tracking(UsageMetrics.tileValue * Design.largeTracking).monospacedDigit()
                .lineLimit(1).padding(.top, UsageMetrics.tileValueTop)
            Text(caption).figtree(UsageMetrics.tileCaption).foregroundStyle(palette.muted)
                .lineLimit(1).padding(.top, UsageMetrics.tileCaptionTop)
        }
        .padding(UsageMetrics.tilePadding)
        .padding(SettingsDesign.border)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .background(palette.paper.opacity(UsageMetrics.tileFill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(UsageMetrics.tileBorder)))
    }
}
