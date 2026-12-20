import SwiftUI

/// One row of the local models card: what it is and how it stands.
struct ModelItemRow: View {
    let entry: ModelEntry
    let strings: Strings
    let last: Bool
    let install: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)

        return HStack(spacing: Metrics.gap) {
            VStack(alignment: .leading, spacing: Metrics.detailTop) {
                Text(entry.title).figtree(Metrics.titleSize, .medium)
                Text(entry.detail).figtree(Metrics.detailSize)
                    .lineHeight(Metrics.detailLineHeight, size: Metrics.detailSize)
                    .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            standing(palette)
        }
        .padding(.vertical, Metrics.rowPadding).padding(.bottom, last ? 0 : Metrics.border)
        .frame(minHeight: Metrics.rowHeight)
        .overlay(alignment: .bottom) { divider(palette) }
    }

    @ViewBuilder private func standing(_ palette: Palette) -> some View {
        switch entry.standing {
        case .upToDate: current(palette)
        case .working(let label):
            Text(label).figtree(Metrics.stateSize, .semibold).monospacedDigit().foregroundStyle(palette.copy)
        case .install:
            Button(strings.copy(.download), action: install).buttonStyle(SoftButton(height: Metrics.installHeight))
        case .idle: EmptyView()
        }
    }

    private func current(_ palette: Palette) -> some View {
        HStack(spacing: Metrics.stateGap) {
            IconView(.check, size: Metrics.checkSize, weight: Metrics.checkWeight, color: palette.success)
            Text(strings.copy(.current)).figtree(Metrics.stateSize, .semibold)
        }
        .foregroundStyle(palette.success).fixedSize()
    }

    @ViewBuilder private func divider(_ palette: Palette) -> some View {
        if last { EmptyView() } else { palette.shade.opacity(Metrics.divider).frame(height: 1) }
    }
}

private enum Metrics {
    static let gap: CGFloat = 16
    static let detailTop: CGFloat = 2
    static let titleSize: CGFloat = 14
    static let detailSize: CGFloat = 12.5
    static let detailLineHeight = 1.4
    static let rowHeight: CGFloat = 48
    static let rowPadding: CGFloat = 5
    static let border: CGFloat = 1
    static let divider = 0.07
    static let stateGap: CGFloat = 6
    static let stateSize: CGFloat = 13
    static let checkSize: CGFloat = 17
    static let checkWeight: CGFloat = 1.9
    static let installHeight: CGFloat = 34
}
