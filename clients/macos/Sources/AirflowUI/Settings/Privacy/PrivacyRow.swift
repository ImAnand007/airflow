import SwiftUI

/// One line of a privacy card: what it is, a line of help and the control at its end.
struct PrivacyRow<Trailing: View>: View {
    let title: String
    let hint: String
    var last = false
    @ViewBuilder let trailing: () -> Trailing
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: Metrics.rowGap) {
            VStack(alignment: .leading, spacing: Metrics.hintTop) {
                FlowText(title, size: Metrics.titleSize, weight: .medium)
                FlowText(hint, size: Metrics.hintSize, lineHeight: Metrics.hintLineHeight)
                    .foregroundStyle(palette.muted)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing()
        }
        .padding(.vertical, Metrics.rowPadding).padding(.bottom, last ? 0 : Metrics.border)
        .frame(minHeight: Metrics.rowHeight)
        .overlay(alignment: .bottom) { palette.shade.opacity(last ? 0 : Metrics.divider).frame(height: 1) }
    }
}

private enum Metrics {
    static let rowGap: CGFloat = 16
    static let hintTop: CGFloat = 2
    static let titleSize: CGFloat = 14
    static let hintSize: CGFloat = 12.5
    static let hintLineHeight = 1.4
    static let rowPadding: CGFloat = 5
    static let rowHeight: CGFloat = 50
    static let border: CGFloat = 1
    static let divider = 0.07
}
