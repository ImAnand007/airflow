import AppKit
import FreefallUI

@MainActor
final class MarkCanvas {
    private struct Entry {
        let annotation: Annotation
        let layer: CALayer
    }

    private let panel: NSPanel
    private let root = CALayer()
    private var entries: [Entry] = []
    private let fadeDuration: TimeInterval = 0.18

    init(panel: NSPanel, visible: CGRect) {
        self.panel = panel
        panel.setFrame(visible, display: false)
        let view = NSView(frame: CGRect(origin: .zero, size: visible.size))
        root.frame = view.bounds
        root.masksToBounds = true
        view.layer = root
        view.wantsLayer = true
        panel.contentView = view
    }

    func display(_ annotations: [Annotation]) {
        guard annotations != entries.map(\.annotation) else { return }

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        var previous = entries
        var row = 0
        entries = annotations.map { annotation in
            defer { if annotation.target == nil { row += 1 } }
            if let index = previous.firstIndex(where: { $0.annotation == annotation }) {
                let entry = previous.remove(at: index)
                if annotation.target == nil, let bubble = entry.layer.sublayers?.first {
                    bubble.frame = MarkLayout(visible: annotation.visible).note(bubble.bounds.size, row: row)
                }
                return entry
            }
            let layer = annotation.makeLayer(scale: panel.backingScaleFactor, row: row)
            root.addSublayer(layer)
            fade(layer, to: 1)
            return Entry(annotation: annotation, layer: layer)
        }
        CATransaction.setCompletionBlock { [previous] in
            for entry in previous { entry.layer.removeFromSuperlayer() }
        }
        for entry in previous { fade(entry.layer, to: 0) }
        CATransaction.commit()
        if !panel.isVisible { panel.orderFrontRegardless() }
    }

    func dismiss() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock { [panel] in panel.orderOut(nil) }
        fade(root, to: 0)
        CATransaction.commit()
    }

    private func fade(_ layer: CALayer, to opacity: Float) {
        let animation = CABasicAnimation(keyPath: "opacity")
        animation.duration = fadeDuration
        animation.fromValue = opacity == 1 ? 0 : layer.presentation()?.opacity ?? layer.opacity
        animation.toValue = opacity
        animation.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        layer.opacity = opacity
        layer.add(animation, forKey: "fade")
    }
}
