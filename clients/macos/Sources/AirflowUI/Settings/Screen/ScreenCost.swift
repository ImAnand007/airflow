import SwiftUI

/// What one picture usually costs, as the Screen page reports it: not a reading of this Mac.
///
/// The time is the offline median of a 3024x1964 window in `documentation/DECISIONS.md`. The size is the median of
/// 1,130 pictures sent in recorded tasks of 22 December 2026 (122 kB, nine in ten under 162 kB).
struct PictureCost {
    /// Time to prepare one picture, in milliseconds.
    static let preparationInMilliseconds = 45.0
    /// Size of one encoded picture, in kilobytes.
    static let sizeInKilobytes = 120.0
    /// Pictures attached to one turn.
    static let picturesPerTurn = 1
}

/// The three cost readings of the Screen page, side by side.
struct ScreenCost: View {
    let strings: Strings

    var body: some View {
        let preparation = ScreenCopy.approximately + reading(PictureCost.preparationInMilliseconds, ScreenCopy.milliseconds)
        let size = ScreenCopy.approximately + reading(PictureCost.sizeInKilobytes, ScreenCopy.kilobytes)
        let perTurn = reading(Double(PictureCost.picturesPerTurn), ScreenCopy.perTurn)

        return SettingsSection(strings(ScreenCopy.typicalHeading)) {
            HStack(spacing: Metrics.tileGap) {
                CostTile(value: preparation, caption: strings(ScreenCopy.prepareEachPicture))
                CostTile(value: size, caption: strings(ScreenCopy.perPictureSent))
                CostTile(value: perTurn, caption: strings(ScreenCopy.whileTaskLasts))
            }
        }
    }

    private func reading(_ value: Double, _ unit: Phrase) -> String {
        number(value) + " " + strings(unit)
    }

    private func number(_ value: Double) -> String {
        let locale = Locale(identifier: strings.spanish ? "es_AR" : "en")
        return value.formatted(.number.locale(locale).precision(.fractionLength(0...1)))
    }
}

private enum Metrics {
    static let tileGap: CGFloat = 10
    /// The design's tile box is 61 pt, so the caption keeps 11.5 pt above the bottom edge.
    static let tilePadding = EdgeInsets(top: 11, leading: 14, bottom: 11.5, trailing: 14)
    static let tileRadius: CGFloat = 12
    static let tileFill = 0.04
    static let tileValue: CGFloat = 18
    static let tileValueHeight: CGFloat = 21.6
    static let tileCaptionLineHeight = 1.2
    static let tileCaptionTop: CGFloat = 2
}

private struct CostTile: View {
    let value: String
    let caption: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return VStack(alignment: .leading, spacing: Metrics.tileCaptionTop) {
            valueText(value).figtree(Metrics.tileValue, .semibold)
                .tracking(Metrics.tileValue * Design.smallTracking).monospacedDigit()
                .frame(height: Metrics.tileValueHeight, alignment: .leading)
                .foregroundStyle(palette.ink)
            FlowText(caption, size: SettingsDesign.rowHint, lineHeight: Metrics.tileCaptionLineHeight)
                .foregroundStyle(palette.muted)
        }
        .padding(Metrics.tilePadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(palette.shade.opacity(Metrics.tileFill), in: RoundedRectangle(cornerRadius: Metrics.tileRadius))
    }

    private func valueText(_ value: String) -> Text {
        var attributed = AttributedString(value)

        // Figtree has no approximation mark, so it takes the system font the design falls back to.
        if let mark = attributed.range(of: ScreenCopy.approximationMark) {
            attributed[mark].font = .system(size: Metrics.tileValue, weight: .semibold)
        }

        return Text(attributed)
    }
}
