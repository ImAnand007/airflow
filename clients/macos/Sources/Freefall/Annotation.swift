import AppKit
import FreefallCore
import FreefallProtocol
import FreefallUI

private enum Metrics {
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
        let font = NSFont(name: "Figtree-SemiBold", size: Design.labelSize)
            ?? NSFont(name: "Figtree", size: Design.labelSize) ?? NSFont.systemFont(ofSize: Design.labelSize)
        let width = (label as NSString).size(withAttributes: [.font: font]).width
        let size = label.isEmpty ? CGSize.zero : CGSize(width: ceil(width) + 26, height: 30)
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
            layer.addSublayer(bubble(frame: frame, font: font, scale: scale))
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

    @MainActor
    private func bubble(frame: CGRect, font: NSFont, scale: CGFloat) -> CALayer {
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
        let lineHeight = ceil(font.ascender - font.descender + font.leading)
        text.frame = background.bounds.insetBy(dx: 8, dy: floor((frame.height - lineHeight) / 2))
        background.addSublayer(text)
        return background
    }
}
