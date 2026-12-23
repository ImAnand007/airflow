import SwiftUI

/// One card of the guide's stage: what it is, what it is for and what can be done about it.
struct StageRow<Leading: View, Trailing: View>: View {
    let title: String
    let purpose: String
    var hint: String?
    @ViewBuilder let leading: () -> Leading
    @ViewBuilder let trailing: () -> Trailing
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Design.cardRadius)
        return HStack(spacing: Design.Space.section) {
            leading()
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                FlowText(title, size: Design.TypeSize.permission, weight: .semibold,
                         lineHeight: Metrics.titleLine)
                    .foregroundStyle(palette.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                FlowText(purpose, size: Design.TypeSize.detail, weight: .regular,
                         lineHeight: Metrics.purposeLine)
                    .foregroundStyle(palette.muted)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let hint {
                    FlowText(hint, size: Design.TypeSize.caption, weight: .regular,
                             lineHeight: Metrics.hintLine)
                        .foregroundStyle(palette.muted)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            trailing()
        }
        .padding(.horizontal, Design.Space.control).padding(.vertical, Design.Space.inline)
        .padding(Metrics.border)
        .background(palette.paper.opacity(Design.Alpha.field), in: shape)
        .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.hairline)))
    }
}

struct StageButton: ButtonStyle {
    @Environment(\.colorScheme) private var scheme

    func makeBody(configuration: Configuration) -> some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Design.buttonRadius)
        return configuration.label
            .figtree(Design.TypeSize.body, .medium)
            .padding(.horizontal, Metrics.buttonInset)
            .frame(height: Design.control)
            .foregroundStyle(palette.ink)
            .background(palette.paper.opacity(Design.Alpha.button), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(Design.Alpha.border)))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

private enum Metrics {
    static let border: CGFloat = 1
    static let buttonInset: CGFloat = 17
    static let titleLine = normalLine(Design.TypeSize.permission)
    static let purposeLine = normalLine(Design.TypeSize.detail)
    static let hintLine = normalLine(Design.TypeSize.caption)

    /// The browser rounds a `normal` line box up to the device pixel grid.
    static func normalLine(_ size: CGFloat) -> Double {
        Double((size * 2.4).rounded(.up) / 2) / Double(size)
    }
}
