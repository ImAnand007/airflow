import AppKit
import FreefallCore
import FreefallProtocol
import FreefallUI

private enum Metrics {
    /// The design's family and the semibold instance its label uses.
    static let fontFamily = "Figtree"
    static let semiboldFont = "Figtree-SemiBold"
    /// Room around the label's one line of text, as in the design's 7px 13px padding.
    static let labelPaddingX: CGFloat = 13
    static let labelPaddingY: CGFloat = 7
    static let ringStroke: CGFloat = Design.ringWidth
    static let halo: CGFloat = Design.halo
    /// The halo band starts where the ring's stroke ends.
    static let haloSpread: CGFloat = halo / 2 + ringStroke / 2
}

struct Annotation: Equatable {
    let visible: CGRect
    let target: CGRect?
    let shape: MarkShape
    let label: String
    let isGuideStep: Bool
    let isCurrent: Bool
    let until: ContinuousClock.Instant

    @MainActor
    static func collect(_ layer: LayerModel, screens: [NSScreen], main: NSScreen?) -> [Self] {
        let frames = screens.map(\.frame)
        func anchored(_ frame: Frame, shape: MarkShape, label: String, step: GuideStep?,
                      until: ContinuousClock.Instant) -> Self? {
            guard let target = placement(frame, screens: frames),
                  let screen = screens.first(where: { $0.frame.contains(target) }) else { return nil }

            return Self(visible: screen.visibleFrame, target: target, shape: shape, label: label,
                        isGuideStep: step != nil, isCurrent: step?.isCurrent ?? false, until: until)
        }

        let steps = layer.isGuiding ? guideSteps(drawLabels(layer.marks)) : []
        var drawn = 0
        let marks = layer.marks.compactMap { mark -> Self? in
            switch mark.content {
            case .ring(let ring):
                return anchored(ring.frame, shape: .box, label: ring.label, step: nil, until: mark.until)
            case .draw(let drawing):
                let step = steps.indices.contains(drawn) ? steps[drawn] : nil
                drawn += 1
                return anchored(drawing.frame, shape: drawing.shape,
                                label: step?.drawnLabel ?? drawing.label, step: step, until: mark.until)
            case .note, .clear: return nil
            }
        }
        return marks + layer.notes.compactMap { note -> Self? in
            if let frame = note.content.frame {
                return anchored(frame, shape: .text, label: note.content.text, step: nil, until: note.until)
            }
            guard let main else { return nil }
            return Self(visible: main.visibleFrame, target: nil, shape: .text, label: note.content.text,
                        isGuideStep: false, isCurrent: false, until: note.until)
        }
    }

    private static func drawLabels(_ marks: [Timed<Overlay>]) -> [String] {
        marks.compactMap { mark in
            guard case .draw(let drawing) = mark.content else { return nil }
            return drawing.label
        }
    }

    @MainActor
    func makeLayer(scale: CGFloat, row: Int) -> CAShapeLayer {
        let layout = MarkLayout(visible: visible)
        let font = labelFont
        let line = font.ascender - font.descender + font.leading
        let width = (label as NSString).size(withAttributes: [.font: font]).width
        let size = label.isEmpty ? CGSize.zero
            : CGSize(width: ceil(width) + 2 * Metrics.labelPaddingX, height: line + 2 * Metrics.labelPaddingY)
        let geometry = target.map { layout.mark(shape, around: $0, bubble: size) }
        let layer = CAShapeLayer()
        layer.bounds = visible
        layer.position = CGPoint(x: visible.width / 2, y: visible.height / 2)
        layer.contentsScale = scale
        layer.path = geometry?.path
        layer.fillColor = nil
        let dimmed = isGuideStep && !isCurrent
        let strokeAlpha: CGFloat = dimmed ? Design.stepDimmedAlpha : 1
        let strokeWidth = isGuideStep && isCurrent ? Design.stepCurrentWidth
            : (shape == .arrow ? Design.arrowWidth : Metrics.ringStroke)
        if shape == .highlight {
            let fill = dimmed ? Design.stepDimmedHighlightAlpha : Design.stepHighlightAlpha
            layer.fillColor = Design.ringColor.withAlphaComponent(fill).cgColor
        } else if let path = layer.path {
            layer.strokeColor = Design.ringColor.withAlphaComponent(strokeAlpha).cgColor
            layer.lineWidth = strokeWidth
            layer.lineJoin = .round
            layer.lineCap = .round
            if shape == .box {
                layer.addSublayer(halo(around: path, radius: geometry?.cornerRadius ?? 0, alpha: strokeAlpha))
            }
        }
        if !label.isEmpty {
            let frame = geometry?.bubble ?? layout.note(size, row: row)
            layer.addSublayer(bubble(frame: frame, font: font, line: line, scale: scale))
        }
        return layer
    }

    /// The soft spread the design draws outside the ring's border.
    @MainActor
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

    private var labelFont: NSFont {
        NSFont(name: Metrics.semiboldFont, size: Design.labelSize)
            ?? NSFont(name: Metrics.fontFamily, size: Design.labelSize)
            ?? NSFont.systemFont(ofSize: Design.labelSize)
    }

    @MainActor
    private func bubble(frame: CGRect, font: NSFont, line: CGFloat, scale: CGFloat) -> CALayer {
        let background = CALayer()
        background.frame = frame
        background.cornerRadius = Design.labelRadius
        background.backgroundColor = Design.labelColor.cgColor

        let text = CATextLayer()
        text.contentsScale = scale
        text.string = label
        text.font = font
        text.fontSize = font.pointSize
        text.foregroundColor = NSColor.white.cgColor
        text.alignmentMode = .center
        text.truncationMode = .end
        text.frame = CGRect(x: Metrics.labelPaddingX, y: Metrics.labelPaddingY,
                            width: max(0, frame.width - 2 * Metrics.labelPaddingX), height: line)
        background.addSublayer(text)
        return background
    }
}
