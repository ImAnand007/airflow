import AppKit
import FreefallCore
import FreefallProtocol
import FreefallUI

extension Annotation {
    /// Places every live mark and note of one presentation on the display that holds it.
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
}
