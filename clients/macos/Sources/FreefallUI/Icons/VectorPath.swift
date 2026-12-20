import SwiftUI

/// Reads the path data of the design's drawings, so an icon is its source string and nothing else.
enum VectorPath {
    static func parse(_ data: String) -> Path {
        var reader = VectorReader(data)
        var pen = VectorPen()

        while let command = reader.command() {
            pen.draw(command, from: &reader)
        }
        return pen.path
    }
}

private struct VectorReader {
    private let characters: [Character]
    private var index = 0
    private var last: Character?

    init(_ data: String) { characters = Array(data) }

    mutating func command() -> Character? {
        skipSeparators()
        guard index < characters.count else { return nil }

        if characters[index].isLetter {
            last = characters[index]
            index += 1
            return last
        }
        return repeated
    }

    private var repeated: Character? {
        switch last {
        case "M": "L"
        case "m": "l"
        default: last
        }
    }

    mutating func number() -> CGFloat {
        skipSeparators()
        let start = index
        if index < characters.count, "+-".contains(characters[index]) { index += 1 }
        var seenPoint = false

        while index < characters.count {
            let character = characters[index]
            if character == "." && !seenPoint { seenPoint = true } else if !character.isNumber { break }
            index += 1
        }
        return CGFloat(Double(String(characters[start..<index])) ?? 0)
    }

    mutating func flag() -> Bool {
        skipSeparators()
        guard index < characters.count else { return false }

        defer { index += 1 }
        return characters[index] == "1"
    }

    mutating func point() -> CGPoint {
        CGPoint(x: number(), y: number())
    }

    private mutating func skipSeparators() {
        while index < characters.count, characters[index] == "," || characters[index].isWhitespace { index += 1 }
    }
}

private struct VectorPen {
    var path = Path()
    private var current = CGPoint.zero
    private var start = CGPoint.zero
    private var control: CGPoint?

    mutating func draw(_ command: Character, from reader: inout VectorReader) {
        let relative = command.isLowercase
        var reflected: CGPoint?

        switch command.lowercased() {
        case "m":
            current = resolve(reader.point(), relative)
            start = current
            path.move(to: current)
        case "l": line(to: resolve(reader.point(), relative))
        case "h": line(to: CGPoint(x: reader.number() + (relative ? current.x : 0), y: current.y))
        case "v": line(to: CGPoint(x: current.x, y: reader.number() + (relative ? current.y : 0)))
        case "c":
            let first = resolve(reader.point(), relative)
            reflected = curve(first, from: &reader, relative)
        case "s":
            reflected = curve(mirrored, from: &reader, relative)
        case "q":
            let handle = resolve(reader.point(), relative)
            let end = resolve(reader.point(), relative)
            path.addQuadCurve(to: end, control: handle)
            current = end
            reflected = handle
        case "a": arc(from: &reader, relative)
        case "z":
            path.closeSubpath()
            current = start
        default: break
        }
        control = reflected
    }

    private var mirrored: CGPoint {
        guard let control else { return current }
        return CGPoint(x: 2 * current.x - control.x, y: 2 * current.y - control.y)
    }

    private func resolve(_ point: CGPoint, _ relative: Bool) -> CGPoint {
        relative ? CGPoint(x: current.x + point.x, y: current.y + point.y) : point
    }

    private mutating func line(to point: CGPoint) {
        path.addLine(to: point)
        current = point
    }

    private mutating func curve(_ first: CGPoint, from reader: inout VectorReader, _ relative: Bool) -> CGPoint {
        let second = resolve(reader.point(), relative)
        let end = resolve(reader.point(), relative)
        path.addCurve(to: end, control1: first, control2: second)
        current = end
        return second
    }

    private mutating func arc(from reader: inout VectorReader, _ relative: Bool) {
        let radii = CGSize(width: abs(reader.number()), height: abs(reader.number()))
        let rotation = reader.number() * .pi / 180
        let large = reader.flag()
        let sweep = reader.flag()
        let end = resolve(reader.point(), relative)

        VectorArc(from: current, to: end, radii: radii, rotation: rotation, large: large, sweep: sweep)
            .append(to: &path)
        current = end
    }
}

/// An elliptical arc between two points, drawn as cubic curves of at most a quarter turn each.
private struct VectorArc {
    let from: CGPoint
    let to: CGPoint
    let radii: CGSize
    let rotation: CGFloat
    let large: Bool
    let sweep: Bool

    func append(to path: inout Path) {
        guard radii.width > 0, radii.height > 0, from != to else {
            path.addLine(to: to)
            return
        }
        let cosine = cos(rotation), sine = sin(rotation)
        let halfX = (from.x - to.x) / 2, halfY = (from.y - to.y) / 2
        let x = cosine * halfX + sine * halfY, y = -sine * halfX + cosine * halfY
        let scale = max(1, ((x * x) / (radii.width * radii.width) + (y * y) / (radii.height * radii.height)).squareRoot())
        let rx = radii.width * scale, ry = radii.height * scale
        let numerator = max(0, rx * rx * ry * ry - rx * rx * y * y - ry * ry * x * x)
        let denominator = rx * rx * y * y + ry * ry * x * x
        let factor = (large == sweep ? -1 : 1) * (denominator == 0 ? 0 : (numerator / denominator).squareRoot())
        let centerX = factor * rx * y / ry, centerY = -factor * ry * x / rx
        let center = CGPoint(x: cosine * centerX - sine * centerY + (from.x + to.x) / 2,
                             y: sine * centerX + cosine * centerY + (from.y + to.y) / 2)
        let startAngle = atan2((y - centerY) / ry, (x - centerX) / rx)
        var delta = atan2((-y - centerY) / ry, (-x - centerX) / rx) - startAngle
        if sweep && delta < 0 { delta += 2 * .pi }
        if !sweep && delta > 0 { delta -= 2 * .pi }

        let pieces = max(1, Int((abs(delta) / (.pi / 2)).rounded(.up)))
        let step = delta / CGFloat(pieces)
        let handle = 4 / 3 * tan(step / 4)
        let transform = CGAffineTransform(translationX: center.x, y: center.y).rotated(by: rotation).scaledBy(x: rx, y: ry)

        for piece in 0..<pieces {
            let first = startAngle + CGFloat(piece) * step, second = first + step
            let control1 = CGPoint(x: cos(first) - handle * sin(first), y: sin(first) + handle * cos(first))
            let control2 = CGPoint(x: cos(second) + handle * sin(second), y: sin(second) - handle * cos(second))
            path.addCurve(to: CGPoint(x: cos(second), y: sin(second)).applying(transform),
                          control1: control1.applying(transform), control2: control2.applying(transform))
        }
    }
}
