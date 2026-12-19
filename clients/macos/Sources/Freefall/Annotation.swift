import AppKit
import FreefallCore
import FreefallProtocol
import FreefallUI

struct Annotation: Equatable {
    let visible: CGRect
    let target: CGRect?
    let shape: MarkShape
    let label: String
    let until: ContinuousClock.Instant

    @MainActor
    static func collect(_ layer: LayerModel, screens: [NSScreen], main: NSScreen?) -> [Self] {
        let frames = screens.map(\.frame)
        func anchored(_ frame: Frame, shape: MarkShape, label: String, until: ContinuousClock.Instant) -> Self? {
            guard let target = placement(frame, screens: frames),
                  let screen = screens.first(where: { $0.frame.contains(target) }) else { return nil }

            return Self(visible: screen.visibleFrame, target: target, shape: shape, label: label, until: until)
        }

        let marks = layer.marks.compactMap { mark -> Self? in
            switch mark.content {
            case .ring(let ring): return anchored(ring.frame, shape: .box, label: ring.label, until: mark.until)
            case .draw(let drawing):
                return anchored(drawing.frame, shape: drawing.shape, label: drawing.label, until: mark.until)
            case .note, .clear: return nil
            }
        }
        return marks + layer.notes.compactMap { note in
            if let frame = note.content.frame {
                return anchored(frame, shape: .text, label: note.content.text, until: note.until)
            }
            guard let main else { return nil }
            return Self(visible: main.visibleFrame, target: nil, shape: .text, label: note.content.text, until: note.until)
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
        if shape == .highlight {
            layer.fillColor = Design.ringColor.withAlphaComponent(0.14).cgColor
        } else if let path = layer.path {
            layer.strokeColor = Design.ringColor.cgColor
            layer.lineWidth = shape == .arrow ? Design.arrowWidth : Design.ringWidth
            layer.lineJoin = .round
            layer.lineCap = .round
            if shape == .box {
                let halo = CAShapeLayer()
                let spread = Design.halo / 2 + Design.ringWidth / 2
                let bounds = path.boundingBoxOfPath.insetBy(dx: -spread, dy: -spread)
                halo.path = CGPath(roundedRect: bounds, cornerWidth: Design.ringRadius + spread,
                                   cornerHeight: Design.ringRadius + spread, transform: nil)
                halo.fillColor = nil
                halo.strokeColor = Design.ringColor.withAlphaComponent(0.14).cgColor
                halo.lineWidth = Design.halo
                layer.addSublayer(halo)
            }
        }
        if !label.isEmpty {
            let frame = geometry?.bubble ?? layout.note(size, row: row)
            layer.addSublayer(bubble(frame: frame, font: font, scale: scale))
        }
        return layer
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
