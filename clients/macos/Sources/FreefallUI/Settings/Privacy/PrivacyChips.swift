import SwiftUI

/// Lays chips out in rows that wrap at the available width, as the design's flex wrap does.
struct ChipFlow: Layout {
    let spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = rows(subviews, width: proposal.width ?? .infinity)
        let height = rows.reduce(0) { $0 + $1.height } + spacing * CGFloat(max(0, rows.count - 1))

        return CGSize(width: proposal.width ?? rows.map(\.width).max() ?? 0, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for row in rows(subviews, width: bounds.width) {
            var x = bounds.minX
            for view in row.views {
                let size = view.sizeThatFits(.unspecified)
                view.place(at: CGPoint(x: x, y: y), anchor: .topLeading, proposal: .unspecified)
                x += size.width + spacing
            }
            y += row.height + spacing
        }
    }

    private func rows(_ subviews: Subviews, width: CGFloat)
        -> [(views: [LayoutSubview], width: CGFloat, height: CGFloat)] {
        var rows: [([LayoutSubview], CGFloat, CGFloat)] = []
        var views: [LayoutSubview] = []
        var used: CGFloat = 0
        var height: CGFloat = 0

        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if !views.isEmpty && used + spacing + size.width > width {
                rows.append((views, used, height))
                views = []
                used = 0
                height = 0
            }
            used += (views.isEmpty ? 0 : spacing) + size.width
            height = max(height, size.height)
            views.append(view)
        }

        if !views.isEmpty { rows.append((views, used, height)) }
        return rows
    }
}

/// One chip of the private list. An entry the person added removes itself when tapped.
struct PrivacyChip: View {
    let title: String
    var removeLabel: String?
    var onRemove: (() -> Void)?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if let onRemove {
            Button(action: onRemove) { face }.buttonStyle(.plain)
                .accessibilityLabel(removeLabel ?? title)
        } else {
            face
        }
    }

    private var face: some View {
        SwiftUI.Text(title).figtree(Metrics.chipSize).tracking(Metrics.chipTracking).lineLimit(1).fixedSize()
            .foregroundStyle(Palette(scheme).ink)
            .padding(.horizontal, Metrics.chipInset).frame(height: Metrics.chipHeight)
            .background(Palette(scheme).shade.opacity(Design.Alpha.chip), in: Capsule())
    }
}

/// The bordered button that adds one app or site.
struct AddChip: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(title, action: action).buttonStyle(SoftButton(height: Metrics.chipHeight))
    }
}

private enum Metrics {
    static let chipHeight: CGFloat = 30
    static let chipInset: CGFloat = 11
    static let chipSize: CGFloat = 12.5
    /// The design spaces the chips with no tracking; the renderer's advances run a hair wider, so the row is pulled back to the design's positions.
    static let chipTracking: CGFloat = -0.03
}
