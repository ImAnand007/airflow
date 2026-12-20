import SwiftUI

/// The guide's resting pill: the cloud sits where the design's own view box puts it.
struct RestingPill: View {
    let text: String
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    init(_ text: String) { self.text = text }

    var body: some View {
        HStack(spacing: Design.Space.inline) {
            RestingCloud()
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

/// The cloud scaled by its view box, the way the design's svg does, not by its own bounding box.
private struct RestingCloud: View {
    var body: some View {
        RestingMark().fill(
            LinearGradient(
                stops: [
                    .init(color: Design.peach, location: 0),
                    .init(color: Design.orange, location: Design.cloudStop),
                    .init(color: Design.rose, location: 1)
                ], startPoint: .topLeading, endPoint: .bottomTrailing)
        )
        .frame(width: Design.logoWidth, height: Metrics.cloudHeight)
        .accessibilityHidden(true)
    }
}

private struct RestingMark: Shape {
    func path(in rect: CGRect) -> Path {
        let scale = min(rect.width / Metrics.viewBox.width, rect.height / Metrics.viewBox.height)
        let origin = CGPoint(x: rect.minX + (rect.width - Metrics.viewBox.width * scale) / 2,
                             y: rect.minY + (rect.height - Metrics.viewBox.height * scale) / 2)
        let mark = CGRect(x: origin.x + Metrics.pathBounds.minX * scale,
                          y: origin.y + Metrics.pathBounds.minY * scale,
                          width: Metrics.pathBounds.width * scale, height: Metrics.pathBounds.height * scale)
        return Path(cloudPath(in: mark))
    }
}

private enum Metrics {
    /// The design draws its border inside the box, so the surface has to pay for it.
    static let border: CGFloat = Design.Space.hairline
    static let viewBox = CGSize(width: 64, height: 44)
    /// Bounding box of the cloud path inside its view box.
    static let pathBounds = CGRect(x: 4.0705, y: 1.7562, width: 58.6996, height: 40.2639)
    static let cloudHeight: CGFloat = (Design.logoWidth * Design.logoRatio).rounded()
}
