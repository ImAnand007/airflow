import SwiftUI

/// The guide's resting pill: the cloud sits where the design's own view box puts it.
struct RestingPill: View {
    let text: String
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    init(_ text: String) { self.text = text }

    var body: some View {
        HStack(spacing: Design.Space.inline) {
            CloudLogo(width: Design.logoWidth)
            FlowText(text, size: Design.TypeSize.body, weight: .regular, lineHeight: Design.bubbleLineHeight)
                .foregroundStyle(palette.muted)
        }
        .padding(.leading, Design.Space.section + Metrics.border)
        .padding(.trailing, Design.Space.inset + Metrics.border)
        .padding(.vertical, Design.Space.compact)
        .frame(minHeight: Design.control)
        .glass(Design.pillRadius, pill: true)
    }
}

private enum Metrics {
    /// The design draws its border inside the box, so the surface has to pay for it.
    static let border: CGFloat = Design.Space.hairline
}
