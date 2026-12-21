import FreefallProtocol
import CoreGraphics

private enum Metrics {
    /// Room between the target and the outer edge of its ring.
    static let ringMargin: CGFloat = 6
    static let ringStroke: CGFloat = Design.ringWidth
    /// The design draws a border inside its box, so the stroke centre sits half a stroke in.
    static let ringRadius: CGFloat = Design.ringRadius - ringStroke / 2
    static let boxInset: CGFloat = ringMargin - ringStroke / 2
    /// Room kept for the stroke and its halo at the edge of a display.
    static let bleed: CGFloat = 3
    static let noteGap: CGFloat = 8
    static let noteLift: CGFloat = 80
    static let captionSize = CGSize(width: 600, height: 200)
    static let highlightRadius: CGFloat = 4
    static let arrowLength: CGFloat = 44
    static let arrowHead: CGFloat = 10
    static let arrowWing: CGFloat = 6
    static let minimumBubbleWidth: CGFloat = 40
    /// Where the design draws the curved pointer from the target's near bottom corner.
    static let arrowTipOutset: CGFloat = 10
    static let arrowTipDrop: CGFloat = 18
    /// Where the design draws the label from the arrow's tail point.
    static let labelGap: CGFloat = 13.5
    static let labelRise: CGFloat = 2
}

/// Geometry in global, bottom-left AppKit coordinates.
public struct MarkGeometry {
    /// Outline, stroke or highlight band. Text has no path.
    public let path: CGPath?
    /// Padded label bounds, absent for an empty label.
    public let bubble: CGRect?
    /// Corner radius of a rounded outline, zero for every other shape.
    public let cornerRadius: CGFloat

    /// Carries what was drawn and the radius a halo has to grow from.
    public init(path: CGPath?, bubble: CGRect?, cornerRadius: CGFloat = 0) {
        self.path = path
        self.bubble = bubble
        self.cornerRadius = cornerRadius
    }
}

/// Positions annotations inside one display's usable area.
public struct MarkLayout {
    /// Room the design keeps between a control and the outer edge of its ring.
    package static let ringMargin: CGFloat = Metrics.ringMargin
    private let area: CGRect
    private let gap = Metrics.noteGap

    /// Reserves room for the stroke and its shadow.
    public init(visible: CGRect) {
        area = visible.insetBy(dx: Metrics.bleed, dy: Metrics.bleed)
    }

    /// Space reserved for the transcript and answer.
    public var captions: CGRect {
        fit(CGRect(x: area.midX - Metrics.captionSize.width / 2, y: area.minY + Metrics.noteLift,
                   width: Metrics.captionSize.width, height: Metrics.captionSize.height))
    }

    /// Positions a measured bubble beside a target or in a stack above the transcript.
    public func note(_ size: CGSize, beside target: CGRect? = nil, row: Int = 0) -> CGRect {
        if let target { return callout(beside: target, size: size, arrow: false).bounds }

        let bottom = captions.maxY + gap + CGFloat(row) * (size.height + gap)
        return fit(CGRect(x: area.midX - size.width / 2, y: bottom, width: size.width, height: size.height))
    }

    /// Resolves a shape and its optional measured caption.
    public func mark(_ shape: MarkShape, around target: CGRect, bubble: CGSize = .zero) -> MarkGeometry {
        let clipped = target.intersection(area)
        let frame = clipped.isEmpty ? fit(target) : clipped
        if shape == .arrow {
            if let curved = toolbarArrow(frame, label: bubble) { return curved }
            let pointer = callout(beside: frame, size: bubble, arrow: true)
            return MarkGeometry(path: pointer.path, bubble: bubble == .zero ? nil : pointer.bounds)
        }

        let path = outline(shape, frame: frame)
        let anchor = path?.boundingBoxOfPath.union(frame) ?? frame
        let radius = shape == .box ? Metrics.ringRadius : 0
        return MarkGeometry(path: path, bubble: bubble == .zero ? nil : note(bubble, beside: anchor),
                            cornerRadius: radius)
    }

    private func toolbarArrow(_ frame: CGRect, label: CGSize) -> MarkGeometry? {
        let reach = Design.arrowTip.x - Design.arrowTail.x
        let space = Design.arrowTail.y - Design.arrowTip.y
        guard area.maxY - frame.maxY < 2 * space, frame.minY - area.minY > space + label.height,
              label.width + reach < area.width / 2 else { return nil }

        let left = frame.midX > area.midX
        let corner = CGPoint(x: left ? frame.minX : frame.maxX, y: frame.minY)
        let tip = CGPoint(x: corner.x + (left ? -Metrics.arrowTipOutset : Metrics.arrowTipOutset),
                          y: corner.y - Metrics.arrowTipDrop)
        func location(_ point: CGPoint) -> CGPoint {
            CGPoint(x: tip.x + (left ? 1 : -1) * (point.x - Design.arrowTip.x),
                    y: tip.y - (point.y - Design.arrowTip.y))
        }
        let tail = location(Design.arrowTail)
        let path = CGMutablePath()
        path.move(to: tail)
        path.addCurve(to: location(Design.arrowEnd), control1: location(Design.arrowControls.0),
                      control2: location(Design.arrowControls.1))
        path.move(to: location(Design.arrowWings.0))
        path.addLines(between: [location(Design.arrowWings.0), tip, location(Design.arrowWings.1)])
        guard area.contains(path.boundingBoxOfPath) else { return nil }
        let lead = left ? Metrics.labelGap : -Metrics.labelGap
        let origin = CGPoint(x: tail.x + lead - (left ? label.width : 0),
                             y: tail.y + Metrics.labelRise - label.height)
        return MarkGeometry(path: path, bubble: label == .zero ? nil : fit(CGRect(origin: origin, size: label)))
    }

    private func outline(_ shape: MarkShape, frame: CGRect) -> CGPath? {
        switch shape {
        case .circle:
            let diameter = min(hypot(frame.width, frame.height) + 2 * Metrics.ringMargin,
                               area.width, area.height)
            let circle = CGRect(x: frame.midX - diameter / 2, y: frame.midY - diameter / 2,
                                width: diameter, height: diameter)
            return CGPath(ellipseIn: fit(circle), transform: nil)
        case .box:
            let box = fit(frame.insetBy(dx: -Metrics.boxInset, dy: -Metrics.boxInset))
            return CGPath(roundedRect: box, cornerWidth: Metrics.ringRadius, cornerHeight: Metrics.ringRadius,
                          transform: nil)
        case .underline:
            let bottom = max(area.minY, frame.minY - Metrics.ringMargin)
            let line = CGMutablePath()
            line.move(to: CGPoint(x: frame.minX, y: bottom))
            line.addLine(to: CGPoint(x: frame.maxX, y: bottom))
            return line
        case .highlight:
            return CGPath(roundedRect: frame, cornerWidth: Metrics.highlightRadius,
                          cornerHeight: Metrics.highlightRadius, transform: nil)
        case .text, .arrow: return nil
        }
    }

    private func callout(beside frame: CGRect, size: CGSize, arrow: Bool) -> (bounds: CGRect, path: CGPath?) {
        let left = frame.minX - area.minX
        let right = area.maxX - frame.maxX
        let above = area.maxY - frame.maxY
        let below = frame.minY - area.minY
        let length: CGFloat = arrow ? Metrics.arrowLength : 0
        let vertical = max(left, right) < size.width + length + gap &&
            max(above, below) >= size.height + length + gap
        let direction: CGFloat = (vertical ? above >= below : right >= left) ? 1 : -1
        let room = vertical ? max(above, below) : max(left, right)
        let edge = vertical ? (direction > 0 ? frame.maxY : frame.minY) : (direction > 0 ? frame.maxX : frame.minX)
        let center = vertical ? frame.midX : frame.midY
        func point(_ distance: CGFloat, _ offset: CGFloat = 0) -> CGPoint {
            let along = edge + direction * distance
            return vertical ? CGPoint(x: center + offset, y: along) : CGPoint(x: along, y: center + offset)
        }

        let available = room - length - gap
        let width = vertical || available < Metrics.minimumBubbleWidth ? size.width : min(size.width, available)
        let middle = point(length + gap + (vertical ? size.height : width) / 2)
        let bounds = fit(CGRect(x: middle.x - width / 2, y: middle.y - size.height / 2,
                                width: width, height: size.height))
        guard arrow else { return (bounds, nil) }

        let wing = min(Metrics.arrowWing, vertical ? frame.midX - area.minX : frame.midY - area.minY,
                       vertical ? area.maxX - frame.midX : area.maxY - frame.midY)
        let path = CGMutablePath()
        path.addLines(between: [point(min(length, room)), point(0)])
        path.addLines(between: [point(min(Metrics.arrowHead, room), wing), point(0),
                                point(min(Metrics.arrowHead, room), -wing)])
        return (bounds, path)
    }

    private func fit(_ rect: CGRect) -> CGRect {
        let width = min(rect.width, area.width)
        let height = min(rect.height, area.height)
        return CGRect(x: max(area.minX, min(rect.minX, area.maxX - width)),
                      y: max(area.minY, min(rect.minY, area.maxY - height)), width: width, height: height)
    }
}
