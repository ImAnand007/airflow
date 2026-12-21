import SwiftUI

/// The design's cloud, scaled by its svg view box so the path keeps the margins the browser gives it.
struct CloudLogo: View {
    let width: CGFloat

    var body: some View {
        CloudViewBox().fill(
            LinearGradient(
                stops: [
                    .init(color: Design.peach, location: 0),
                    .init(color: Design.orange, location: Design.cloudStop),
                    .init(color: Design.rose, location: 1)
                ], startPoint: .topLeading, endPoint: .bottomTrailing)
        )
        .frame(width: width, height: (width * Design.logoRatio).rounded())
        .accessibilityHidden(true)
    }
}

private struct CloudViewBox: Shape {
    func path(in rect: CGRect) -> Path {
        let scale = min(rect.width / Metrics.viewBox.width, rect.height / Metrics.viewBox.height)
        let origin = CGPoint(x: rect.minX + (rect.width - Metrics.viewBox.width * scale) / 2,
                             y: rect.minY + (rect.height - Metrics.viewBox.height * scale) / 2)
        let mark = CGRect(x: origin.x + Metrics.pathBounds.minX * scale,
                          y: origin.y + Metrics.pathBounds.minY * scale,
                          width: Metrics.pathBounds.width * scale,
                          height: Metrics.pathBounds.height * scale)
        return Path(cloudPath(in: mark))
    }
}

private enum Metrics {
    static let viewBox = CGSize(width: 64, height: 44)
    /// Bounding box of the cloud path inside its view box.
    static let pathBounds = CGRect(x: 4.0705, y: 1.7562, width: 58.6996, height: 40.2639)
}
