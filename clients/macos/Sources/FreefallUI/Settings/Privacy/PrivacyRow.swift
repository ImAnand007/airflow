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
                Text(title).figtree(Metrics.titleSize, .medium)
                    .frame(height: Metrics.titleSize * Metrics.titleLineHeight, alignment: .leading)
                Text(hint).figtree(Metrics.hintSize)
                    .frame(height: Metrics.hintSize * Metrics.hintLineHeight, alignment: .topLeading)
                    .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, Metrics.contentDrop)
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
    static let titleLineHeight: CGFloat = 1.2
    static let hintSize: CGFloat = 12.5
    static let hintLineHeight: CGFloat = 1.4
    static let rowPadding: CGFloat = 5
    static let rowHeight: CGFloat = 50
    static let border: CGFloat = 1
    static let divider = 0.07
    /// The design centres the copy in a box that counts its border; an overlay stroke does not, so the copy drops by half of it.
    static let contentDrop: CGFloat = 2
}
