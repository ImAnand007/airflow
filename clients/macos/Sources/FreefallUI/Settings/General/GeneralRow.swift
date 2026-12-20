import SwiftUI

/// One line of a General card: what it is, a line of help and the control at its end.
///
/// The title is set on the line box the design's browser gives it. The settings kit draws row
/// titles with the system text, whose taller box grows a row that carries a hint and moves the
/// control at its end down.
struct GeneralRow<Trailing: View>: View {
    let title: String
    var hint = ""
    var compact = false
    var last = false
    @ViewBuilder let trailing: () -> Trailing
    @Environment(\.colorScheme) private var scheme

    init(_ title: String, hint: String = "", compact: Bool = false, last: Bool = false,
         @ViewBuilder trailing: @escaping () -> Trailing) {
        self.title = title
        self.hint = hint
        self.compact = compact
        self.last = last
        self.trailing = trailing
    }

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: SettingsDesign.rowGap) {
            VStack(alignment: .leading, spacing: SettingsDesign.rowHintTop) {
                FlowText(title, size: SettingsDesign.rowTitle, weight: .medium, lineHeight: Metrics.titleLineHeight)
                if !hint.isEmpty {
                    FlowText(hint, size: SettingsDesign.rowHint, lineHeight: SettingsDesign.rowHintLineHeight)
                        .foregroundStyle(palette.muted)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            trailing()
        }
        .padding(.vertical, SettingsDesign.rowPadding).padding(.bottom, last ? 0 : SettingsDesign.border)
        .frame(minHeight: compact ? SettingsDesign.compactRowHeight : SettingsDesign.rowHeight)
        .overlay(alignment: .bottom) { palette.shade.opacity(last ? 0 : SettingsDesign.divider).frame(height: 1) }
    }
}

private enum Metrics {
    static let titleLineHeight = 1.2
}
