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
    private let cursorContainer = CALayer()
    private let cursorGlyph = CAShapeLayer()
    private var entries: [Entry] = []
    private var cursorTarget: CGPoint?
    private let fadeDuration: TimeInterval = 0.18
    private let cursorScale: CGFloat = 0.7

    init(panel: NSPanel, visible: CGRect) {
        self.panel = panel
        panel.setFrame(visible, display: false)
        let view = NSView(frame: CGRect(origin: .zero, size: visible.size))
        root.frame = view.bounds
        root.masksToBounds = true
        view.layer = root
        view.wantsLayer = true
        panel.contentView = view
        cursorContainer.bounds = visible
        cursorContainer.position = CGPoint(x: visible.width / 2, y: visible.height / 2)
        cursorContainer.zPosition = 1
        root.addSublayer(cursorContainer)
        cursorGlyph.path = Self.cursorPath(scale: cursorScale)
        cursorGlyph.bounds = CGRect(x: 0, y: 0, width: 24 * cursorScale, height: 24 * cursorScale)
        cursorGlyph.anchorPoint = CGPoint(x: 6.0 / 24.0, y: 20.0 / 24.0)
        cursorGlyph.fillColor = Design.ringColor.cgColor
        cursorGlyph.strokeColor = NSColor.white.cgColor
        cursorGlyph.lineWidth = 1
        cursorGlyph.lineJoin = .round
        cursorGlyph.isHidden = true
        cursorGlyph.opacity = 0
        cursorContainer.addSublayer(cursorGlyph)
    }

    func display(_ annotations: [Annotation], cursor: CGPoint?, reduceMotion: Bool,
                 cursorSettings: CursorMotionSettings = .standard) {
        let annotationsChanged = annotations != entries.map(\.annotation)
        guard annotationsChanged || cursor != cursorTarget else { return }

        if annotationsChanged {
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
        }
        updateCursor(cursor, reduceMotion: reduceMotion, settings: cursorSettings)
        if !panel.isVisible { panel.orderFrontRegardless() }
    }

    func dismiss() {
        updateCursor(nil, reduceMotion: true, settings: .standard)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        CATransaction.setCompletionBlock { [panel] in panel.orderOut(nil) }
        fade(root, to: 0)
        CATransaction.commit()
    }

    private func updateCursor(_ target: CGPoint?, reduceMotion: Bool, settings: CursorMotionSettings) {
        guard target != cursorTarget else { return }
        let previous = cursorTarget
        cursorTarget = target
        let current = previous == nil ? nil : (cursorGlyph.presentation()?.position ?? cursorGlyph.position)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        cursorGlyph.removeAnimation(forKey: "cursor-move")
        guard let target else {
            cursorGlyph.isHidden = true
            cursorGlyph.opacity = 0
            CATransaction.commit()
            return
        }
        cursorGlyph.isHidden = false
        cursorGlyph.opacity = 1
        if let motion = CursorMotion.retarget(current: current, to: target, reduceMotion: reduceMotion,
                                              settings: settings) {
            cursorGlyph.position = motion.to
            let animation = CABasicAnimation(keyPath: "position")
            animation.fromValue = NSValue(point: motion.from)
            animation.toValue = NSValue(point: motion.to)
            animation.duration = motion.duration
            animation.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
            cursorGlyph.add(animation, forKey: "cursor-move")
        } else {
            cursorGlyph.position = target
        }
        CATransaction.commit()
    }

    private static func cursorPath(scale: CGFloat) -> CGPath {
        let points = [
            CGPoint(x: 6, y: 4), CGPoint(x: 17, y: 10.5), CGPoint(x: 12.4, y: 11.9),
            CGPoint(x: 15.2, y: 16.9), CGPoint(x: 13.2, y: 18), CGPoint(x: 10.4, y: 13),
            CGPoint(x: 7, y: 16.5),
        ]
        let path = CGMutablePath()
        for (index, point) in points.enumerated() {
            let mapped = CGPoint(x: point.x * scale, y: (24 - point.y) * scale)
            if index == 0 {
                path.move(to: mapped)
            } else {
                path.addLine(to: mapped)
            }
        }
        path.closeSubpath()
        return path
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
