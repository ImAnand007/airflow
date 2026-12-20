import SwiftUI

/// The cloud mark of the About page, fitted to its 64 by 44 view box so it keeps the design's margins.
struct AboutLogo: View {
    let width: CGFloat

    var body: some View {
        let frame = CGRect(origin: .zero, size: CGSize(width: width, height: (width * Design.logoRatio).rounded()))
        let mark = AboutCloudMark.markFrame(in: frame)

        AboutCloudMark().fill(gradient(mark, in: frame))
            .frame(width: frame.width, height: frame.height)
            .accessibilityHidden(true)
    }

    private func gradient(_ mark: CGRect, in frame: CGRect) -> LinearGradient {
        LinearGradient(
            stops: [
                .init(color: Design.peach, location: 0),
                .init(color: Design.orange, location: Design.cloudStop),
                .init(color: Design.rose, location: 1),
            ],
            startPoint: UnitPoint(x: mark.minX / frame.width, y: mark.minY / frame.height),
            endPoint: UnitPoint(x: mark.maxX / frame.width, y: mark.maxY / frame.height))
    }
}

/// The cloud path scaled by the view box, not by its own bounding box.
private struct AboutCloudMark: Shape {
    func path(in rect: CGRect) -> Path {
        Path(cloudPath(in: Self.markFrame(in: rect)))
    }

    static func markFrame(in rect: CGRect) -> CGRect {
        let scale = min(rect.width / Metrics.viewBox.width, rect.height / Metrics.viewBox.height)
        let origin = CGPoint(x: rect.minX + (rect.width - Metrics.viewBox.width * scale) / 2,
                             y: rect.minY + (rect.height - Metrics.viewBox.height * scale) / 2)
        let bounds = Metrics.pathBounds
        return CGRect(x: origin.x + bounds.minX * scale, y: origin.y + bounds.minY * scale,
                      width: bounds.width * scale, height: bounds.height * scale)
    }
}

private enum Metrics {
    static let viewBox = CGSize(width: 64, height: 44)
    /// Bounding box of the cloud path inside its view box.
    static let pathBounds = CGRect(x: 4.0705, y: 1.7562, width: 58.6996, height: 40.2639)
}
