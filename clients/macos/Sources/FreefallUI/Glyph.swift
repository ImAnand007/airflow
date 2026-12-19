import SwiftUI

enum Glyph: View {
    case microphone, pointer, check, stop, failure, password, privacy, chevron

    var body: some View {
        let side = self == .chevron ? 12 : Design.iconSize
        let stroke: CGFloat = self == .chevron ? 2.2 : 1.9
        return path.applying(CGAffineTransform(scaleX: side / 24, y: side / 24))
            .stroke(style: StrokeStyle(lineWidth: stroke * side / 24, lineCap: .round, lineJoin: .round))
            .frame(width: side, height: side).accessibilityHidden(true)
    }

    private var path: Path {
        var path = Path()
        switch self {
        case .pointer:
            path.addLines([.init(x: 5, y: 3), .init(x: 19, y: 11), .init(x: 13, y: 13), .init(x: 11, y: 19)])
            path.closeSubpath()
        case .check: path.addLines([.init(x: 5, y: 12.5), .init(x: 9.5, y: 17), .init(x: 19, y: 7.5)])
        case .chevron: path.addLines([.init(x: 9, y: 6), .init(x: 15, y: 12), .init(x: 9, y: 18)])
        case .stop:
            path.addRoundedRect(
                in: CGRect(x: 6, y: 6, width: 12, height: 12), cornerSize: .init(width: 2.5, height: 2.5))
        case .failure:
            path.addEllipse(in: CGRect(x: 3, y: 3, width: 18, height: 18))
            path.addLines([.init(x: 12, y: 7.5), .init(x: 12, y: 13)])
            path.addLines([.init(x: 12, y: 16.5), .init(x: 12, y: 17)])
        case .password:
            path.addRoundedRect(
                in: CGRect(x: 5, y: 11, width: 14, height: 9), cornerSize: .init(width: 2.5, height: 2.5))
            path.move(to: .init(x: 8, y: 11))
            path.addArc(
                center: .init(x: 12, y: 8), radius: 4, startAngle: .degrees(180), endAngle: .degrees(360),
                clockwise: false)
            path.addLine(to: .init(x: 16, y: 11))
        case .microphone:
            path.addRoundedRect(in: CGRect(x: 9, y: 3, width: 6, height: 11), cornerSize: .init(width: 3, height: 3))
            path.move(to: .init(x: 5, y: 11))
            path.addArc(
                center: .init(x: 12, y: 11), radius: 7, startAngle: .degrees(180), endAngle: .zero, clockwise: true)
            path.addLines([.init(x: 12, y: 18), .init(x: 12, y: 21)])
        case .privacy:
            path.addLines([.init(x: 12, y: 3), .init(x: 19, y: 6), .init(x: 19, y: 11.5)])
            path.addCurve(to: .init(x: 12, y: 21), control1: .init(x: 19, y: 16), control2: .init(x: 16, y: 19.1))
            path.addCurve(to: .init(x: 5, y: 11.5), control1: .init(x: 8, y: 19.1), control2: .init(x: 5, y: 16))
            path.addLine(to: .init(x: 5, y: 6))
            path.closeSubpath()
        }
        return path
    }
}
