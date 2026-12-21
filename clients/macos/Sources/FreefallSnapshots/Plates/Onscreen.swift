import AppKit
import FreefallProtocol
import FreefallUI
import SwiftUI

private enum Metrics {
    static let width: CGFloat = 1280
    static let height: CGFloat = 800
    /// The design draws the bubble row this far above the bottom edge of the artboard.
    static let bottom: CGFloat = Design.bottom
    static let scale: CGFloat = 2
}

private enum Text {
    static let search = "buscá vuelos a Bariloche y abrí el prim…"
    static let opening = "Abriendo el primer resultado"
    static let topRight = "Está arriba a la derecha."
    static let export = "Acá: Exportar"
    static let send = "¿Envío esto?"
    static let sendDetail = "Botón «Enviar» de esta página"
    static let listening = "Te escucho."
}

/// One mark of the design: the ring it draws around a control and what else that state adds.
private struct OnscreenMark {
    let shape: MarkShape
    let label: String
    let target: CGRect

    init(ring: CGRect, shape: MarkShape, label: String = "") {
        self.shape = shape
        self.label = label
        let margin = MarkLayout.ringMargin
        target = CGRect(x: ring.minX + margin, y: Metrics.height - ring.maxY + margin,
                        width: ring.width - 2 * margin, height: ring.height - 2 * margin)
    }
}

/// One frame of the on screen design: the bubble it shows and the marks drawn over the page.
private struct OnscreenState {
    let name: String
    let message: FreefallUI.Message
    let marks: [OnscreenMark]
}

extension Gallery {
    /// Renders the five frames of the design over the screen.
    static func onscreen() throws {
        for state in onscreenStates {
            let plate = OnscreenPlate(state: state, marks: marksImage(state), strings: strings)
            try render(plate, state.name, padding: 0)
        }
    }

    /// The design's own order: listening, acting, pointing, asking and listening again.
    private static var onscreenStates: [OnscreenState] {
        let toolbar = CGRect(x: 168, y: 166, width: 944, height: 88)
        let export = CGRect(x: 932, y: 64, width: 100, height: 48)
        let send = CGRect(x: 1030, y: 64, width: 90, height: 48)
        return [
            OnscreenState(name: "onscreen-1", message: .listening(Text.search), marks: []),
            OnscreenState(name: "onscreen-2", message: .acting(Text.opening, strings.copy(.stepOf(2, 2))),
                          marks: [OnscreenMark(ring: toolbar, shape: .box)]),
            OnscreenState(name: "onscreen-3", message: .checking(Text.topRight),
                          marks: [OnscreenMark(ring: export, shape: .box),
                                  OnscreenMark(ring: export, shape: .arrow, label: Text.export)]),
            OnscreenState(name: "onscreen-4", message: .question(Text.send, Text.sendDetail),
                          marks: [OnscreenMark(ring: send, shape: .box)]),
            OnscreenState(name: "onscreen-5", message: .checking(Text.listening), marks: [])
        ]
    }

    /// The marks of one frame, drawn by the same code the screen layer runs.
    private static func marksImage(_ state: OnscreenState) -> CGImage? {
        guard !state.marks.isEmpty else { return nil }
        let canvas = CGRect(x: 0, y: 0, width: Metrics.width, height: Metrics.height)
        let root = CALayer()
        root.bounds = canvas
        for (row, mark) in state.marks.enumerated() {
            let annotation = Annotation(visible: canvas, target: mark.target, shape: mark.shape,
                                        label: mark.label, isGuideStep: false, isCurrent: false, until: .now)
            root.addSublayer(annotation.makeLayer(scale: Metrics.scale, row: row))
        }

        guard let context = CGContext(data: nil, width: Int(canvas.width * Metrics.scale),
                                      height: Int(canvas.height * Metrics.scale), bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        context.scaleBy(x: Metrics.scale, y: Metrics.scale)
        root.render(in: context)
        return context.makeImage()
    }
}

private struct OnscreenPlate: View {
    let state: OnscreenState
    let marks: CGImage?
    let strings: Strings

    var body: some View {
        ZStack(alignment: .bottom) {
            if let marks {
                Image(decorative: marks, scale: Metrics.scale)
            }
            Bubble(state.message, strings: strings) { _ in }
                .padding(.bottom, Metrics.bottom)
        }
        .frame(width: Metrics.width, height: Metrics.height, alignment: .bottom)
    }
}
