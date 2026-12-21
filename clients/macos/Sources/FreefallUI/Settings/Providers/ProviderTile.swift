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

        return ViewThatFits(in: .horizontal) {
            HStack(spacing: Metrics.gap) {
                logo
                providerName(palette)
                Spacer(minLength: 0)
                status
            }
            HStack(spacing: Metrics.gap) {
                logo
                VStack(alignment: .leading, spacing: Metrics.stackGap) {
                    providerName(palette)
                    status
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(minHeight: Metrics.contentHeight)
        .padding(.horizontal, Metrics.inset)
        .padding(.vertical, Metrics.verticalInset)
        .background(palette.paper.opacity(Metrics.fill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Metrics.border)))
        .contentShape(shape)
    }

    private var logo: some View {
        ProviderLogo(account: account, size: Metrics.logo)
    }

    private var status: some View {
        StatusPill(state.text(strings), tone: state.tone)
    }

    private func providerName(_ palette: Palette) -> some View {
        Text(name).figtree(Metrics.nameSize, .medium).lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
            .foregroundStyle(palette.ink)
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
