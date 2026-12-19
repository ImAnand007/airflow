import AppKit
import SwiftUI

package func cloudPath(in rect: CGRect) -> CGPath {
    let source = cloudSourcePath()
    let box = source.boundingBoxOfPath
    guard box.width > 0, box.height > 0 else { return source }

    let scaleX = rect.width / box.width
    let scaleY = rect.height / box.height
    var transform = CGAffineTransform(a: scaleX, b: 0, c: 0, d: scaleY,
                                      tx: rect.minX - box.minX * scaleX, ty: rect.minY - box.minY * scaleY)
    return source.copy(using: &transform) ?? source
}

package enum CloudBrand {
    package static let gradientLocations: [CGFloat] = [0, Design.cloudStop, 1]
    package static let gradientColors: [CGColor] = [
        NSColor(Design.peach).cgColor,
        NSColor(Design.orange).cgColor,
        NSColor(Design.rose).cgColor,
    ]
    package static let aspectRatio: CGFloat = {
        let box = cloudSourcePath().boundingBoxOfPath
        return box.width > 0 ? box.height / box.width : 1
    }()
}

private func cloudSourcePath() -> CGPath {
    let path = CGMutablePath()
    var start = CGPoint(x: 17, y: 42)
    path.move(to: start)
    for arc in [(radius: CGFloat(13), to: CGPoint(x: 14.8, y: 16.2)),
                (radius: CGFloat(18), to: CGPoint(x: 49.5, y: 14)),
                (radius: CGFloat(14), to: CGPoint(x: 48, y: 42))] {
        let geometry = cloudArc(from: start, to: arc.to, radius: arc.radius)
        path.addArc(center: geometry.center, radius: geometry.radius, startAngle: geometry.startAngle,
                    endAngle: geometry.endAngle, clockwise: false)
        start = arc.to
    }
    path.closeSubpath()
    return path
}

private func cloudArc(from start: CGPoint, to end: CGPoint, radius given: CGFloat)
    -> (center: CGPoint, radius: CGFloat, startAngle: CGFloat, endAngle: CGFloat) {
    let halfX = (start.x - end.x) / 2
    let halfY = (start.y - end.y) / 2
    let squared = halfX * halfX + halfY * halfY
    var radius = given
    if squared > radius * radius { radius = squared.squareRoot() }

    let factor = (radius * radius - squared).squareRoot() / squared.squareRoot()
    let center = CGPoint(x: factor * halfY + (start.x + end.x) / 2, y: -factor * halfX + (start.y + end.y) / 2)
    let startAngle = atan2(start.y - center.y, start.x - center.x)
    var endAngle = atan2(end.y - center.y, end.x - center.x)
    while endAngle < startAngle { endAngle += 2 * .pi }
    return (center, radius, startAngle, endAngle)
}

package struct CloudMark: Shape {
    package init() {}

    package func path(in rect: CGRect) -> Path {
        Path(cloudPath(in: rect))
    }
}

package struct Logo: View {
    let width: CGFloat
    package init(_ width: CGFloat) { self.width = width }

    package var body: some View {
        CloudMark().fill(
            LinearGradient(
                stops: [
                    .init(color: Design.peach, location: 0), .init(color: Design.orange, location: Design.cloudStop),
                    .init(color: Design.rose, location: 1),
                ], startPoint: .topLeading, endPoint: .bottomTrailing)
        )
        .frame(width: width, height: (width * Design.logoRatio).rounded()).accessibilityHidden(true)
    }
}

struct Brand: View {
    var body: some View {
        HStack(spacing: Design.Space.brand) {
            Logo(Design.brandWidth)
            Text(Design.brand).figtree(Design.TypeSize.lead, .semibold).tracking(
                Design.TypeSize.lead * Design.smallTracking)
        }
    }
}
