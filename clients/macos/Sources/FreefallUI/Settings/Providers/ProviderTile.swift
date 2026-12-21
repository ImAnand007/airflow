import FreefallProtocol
import SwiftUI

/// One provider of the grid: its logo, product name and state.
struct ProviderTile: View {
    let strings: Strings
    let account: Account
    let name: String
    let state: ProviderState
    var action: (() -> Void)?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if let action {
            Button(action: action) { face }.buttonStyle(.plain)
        } else {
            face
        }
    }

    private var face: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Metrics.radius)

        return TileLayout(gap: Metrics.gap, stackGap: Metrics.stackGap,
                          minimumHeight: Metrics.contentHeight) {
            ProviderLogo(account: account, size: Metrics.logo)
            Text(name).figtree(Metrics.nameSize, .medium).lineLimit(1)
                .foregroundStyle(palette.ink)
            StatusPill(state.text(strings), tone: state.tone)
        }
        .padding(.horizontal, Metrics.inset)
        .padding(.vertical, Metrics.verticalInset)
        .background(palette.paper.opacity(Metrics.fill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Metrics.border)))
        .contentShape(shape)
    }
}

private struct TileLayout: Layout {
    let gap: CGFloat
    let stackGap: CGFloat
    let minimumHeight: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let measured = sizes(of: subviews)
        guard measured.count == 3 else { return .zero }

        let availableWidth = proposal.width ?? .infinity
        let rowWidth = measured[0].width + gap + measured[1].width + gap + measured[2].width

        if rowWidth <= availableWidth {
            let height = max(minimumHeight, measured.map(\.height).max() ?? 0)
            return CGSize(width: availableWidth.isFinite ? availableWidth : rowWidth, height: height)
        }

        let stackedWidth = measured[0].width + gap + max(measured[1].width, measured[2].width)
        let stackedHeight = max(minimumHeight, measured[1].height + stackGap + measured[2].height)

        return CGSize(width: availableWidth.isFinite ? availableWidth : stackedWidth, height: stackedHeight)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let measured = sizes(of: subviews)
        guard measured.count == 3 else { return }

        let logo = measured[0], name = measured[1], status = measured[2]
        let rowWidth = logo.width + gap + name.width + gap + status.width

        if rowWidth <= bounds.width {
            placeSingleRow(logo, name, status, in: bounds, subviews: subviews)
            return
        }

        placeStacked(logo, name, status, in: bounds, subviews: subviews)
    }

    private func placeSingleRow(_ logo: CGSize, _ name: CGSize, _ status: CGSize,
                                in bounds: CGRect, subviews: Subviews) {
        let logoX = bounds.minX
        let nameX = logoX + logo.width + gap
        let statusX = bounds.maxX - status.width

        place(logo, at: CGPoint(x: logoX, y: bounds.midY - logo.height / 2), subviews[0])
        place(name, at: CGPoint(x: nameX, y: bounds.midY - name.height / 2), subviews[1])
        place(status, at: CGPoint(x: statusX, y: bounds.midY - status.height / 2), subviews[2])
    }

    private func placeStacked(_ logo: CGSize, _ name: CGSize, _ status: CGSize,
                              in bounds: CGRect, subviews: Subviews) {
        let contentHeight = name.height + stackGap + status.height
        let top = bounds.midY - contentHeight / 2
        let textX = bounds.minX + logo.width + gap

        place(logo, at: CGPoint(x: bounds.minX, y: top + name.height / 2 - logo.height / 2), subviews[0])
        place(name, at: CGPoint(x: textX, y: top), subviews[1])
        place(status, at: CGPoint(x: textX, y: top + name.height + stackGap), subviews[2])
    }

    private func place(_ size: CGSize, at point: CGPoint, _ subview: Subviews.Element) {
        subview.place(at: point, anchor: .topLeading,
                      proposal: ProposedViewSize(width: size.width, height: size.height))
    }

    private func sizes(of subviews: Subviews) -> [CGSize] {
        subviews.map { $0.sizeThatFits(.unspecified) }
    }
}

private enum Metrics {
    static let height: CGFloat = 40
    static let radius: CGFloat = 10
    static let inset: CGFloat = 12
    static let verticalInset: CGFloat = 8
    static let contentHeight: CGFloat = height - verticalInset * 2
    static let gap: CGFloat = 8
    static let stackGap: CGFloat = 4
    static let logo: CGFloat = 18
    static let nameSize: CGFloat = 13.5
    static let fill = 0.62
    static let border = 0.08
}
