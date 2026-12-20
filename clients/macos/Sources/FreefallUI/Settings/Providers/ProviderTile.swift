import FreefallProtocol
import SwiftUI

/// One provider of the grid: its product name and its state.
struct ProviderTile: View {
    let strings: Strings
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

        return HStack(spacing: Metrics.gap) {
            Text(name).figtree(Metrics.nameSize, .medium).lineLimit(1)
                .foregroundStyle(palette.ink)
                .frame(maxWidth: .infinity, alignment: .leading)
            StatusPill(state.text(strings), tone: state.tone)
        }
        .padding(.horizontal, Metrics.inset)
        .frame(height: Metrics.height)
        .background(palette.paper.opacity(Metrics.fill), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Metrics.border)))
        .contentShape(shape)
    }
}

private enum Metrics {
    static let height: CGFloat = 40
    static let radius: CGFloat = 10
    static let inset: CGFloat = 13
    static let gap: CGFloat = 10
    static let nameSize: CGFloat = 13.5
    static let fill = 0.62
    static let border = 0.08
}
