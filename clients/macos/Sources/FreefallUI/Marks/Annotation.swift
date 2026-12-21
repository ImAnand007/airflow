import AppKit
import CoreGraphics
import FreefallProtocol

private enum Metrics {
    /// The design's ring line and the soft spread it draws outside it.
    static let ringStroke: CGFloat = Design.ringWidth
    static let halo: CGFloat = Design.halo
    /// The halo band starts where the ring's stroke ends.
    static let haloSpread: CGFloat = halo / 2 + ringStroke / 2
}

/// One mark drawn over the screen: its target, its shape, its words and its lifetime.
package struct Annotation: Equatable {
    package let visible: CGRect
    package let target: CGRect?
    package let shape: MarkShape
    package let label: String
    package let isGuideStep: Bool
    package let isCurrent: Bool
    package let until: ContinuousClock.Instant

    /// Carries one mark with everything its layer tree needs.
    package init(visible: CGRect, target: CGRect?, shape: MarkShape, label: String,
                 isGuideStep: Bool, isCurrent: Bool, until: ContinuousClock.Instant) {
        self.visible = visible
        self.target = target
        self.shape = shape
        self.label = label
        self.isGuideStep = isGuideStep
        self.isCurrent = isCurrent
        self.until = until
    }

    /// The layer tree of one mark, in the coordinates of the display it is drawn on.
    @MainActor
    package func makeLayer(scale: CGFloat, row: Int) -> CAShapeLayer {
        let layout = MarkLayout(visible: visible)
        let text = MarkLabel(label)
        let geometry = target.map { layout.mark(shape, around: $0, bubble: text.size) }
        let layer = CAShapeLayer()
        layer.bounds = visible
        layer.position = CGPoint(x: visible.width / 2, y: visible.height / 2)
        layer.contentsScale = scale
        layer.path = geometry?.path
        layer.fillColor = nil
        stroke(layer, geometry: geometry)

        if !label.isEmpty {
            let frame = geometry?.bubble ?? layout.note(text.size, row: row)
            layer.addSublayer(text.layer(at: frame, scale: scale))
        }
        return layer
    }

    private func stroke(_ layer: CAShapeLayer, geometry: MarkGeometry?) {
        let dimmed = isGuideStep && !isCurrent
        let alpha: CGFloat = dimmed ? Design.stepDimmedAlpha : 1

        if shape == .highlight {
            let fill = dimmed ? Design.stepDimmedHighlightAlpha : Design.stepHighlightAlpha
            layer.fillColor = Design.ringColor.withAlphaComponent(fill).cgColor
            return
        }
        guard let path = layer.path else { return }

        layer.strokeColor = Design.ringColor.withAlphaComponent(alpha).cgColor
        layer.lineWidth = shape == .arrow ? Design.arrowWidth : Metrics.ringStroke
        layer.lineJoin = .round
        layer.lineCap = .round

        if shape == .box {
            layer.addSublayer(halo(around: path, radius: geometry?.cornerRadius ?? 0, alpha: alpha))
        }
    }

    /// The soft spread the design draws outside the ring's border.
    private func halo(around path: CGPath, radius: CGFloat, alpha: CGFloat) -> CAShapeLayer {
        let halo = CAShapeLayer()
        let bounds = path.boundingBoxOfPath.insetBy(dx: -Metrics.haloSpread, dy: -Metrics.haloSpread)
        let corner = radius + Metrics.haloSpread
        halo.path = CGPath(roundedRect: bounds, cornerWidth: corner, cornerHeight: corner, transform: nil)
        halo.fillColor = nil
        halo.strokeColor = Design.ringColor.withAlphaComponent(Design.stepHighlightAlpha * alpha).cgColor
        halo.lineWidth = Metrics.halo
        return halo
    }
}
