import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    static func bubbles() throws {
        let states: [(String, FreefallUI.Message)] = [
            ("rest", .rest("Mantené ⌥ para hablar")),
            ("listening", .listening("abrí Chrome y andá a…")),
            ("thinking", .thinking("Pensando…")),
            ("acting", .acting("Abriendo Wikipedia", "2 de 3")),
            ("confirm", .question("¿Envío esto?", "Botón «Enviar» en Mail")),
            ("answer", .answer("El Aconcagua mide 6.961 metros.")),
            ("done", .done("Listo")),
            ("error", .failure("No encontré el botón «Exportar» en esta ventana.")),
            ("stopped", .stopped("Frenado")),
            ("password", .password("entrá con la clave •••")),
            ("private", .privacy("Esta página es privada. La resuelvo solo acá.")),
            ("background", .background("Sigue en Chrome", "4 de 6")),
            ("looking", .looking("Viendo Ajedrez")),
            ("checking", .checking("Comprobando el resultado…")),
            ("guiding", .guiding(step: 2, text: "Elegí «Exportar a…»", progress: "2 de 3")),
            ("live", .conversing("Te escucho"))
        ]
        for (name, message) in states {
            let bubble = Bubble(message, strings: strings, compact: true) { _ in }
            try render(bubble.frame(maxWidth: Design.bubbleWidth)
                .frame(width: Metrics.tile, height: Metrics.frame)
                .frame(width: Metrics.plate, height: Metrics.frame), "bubble-" + name, padding: Metrics.padding)
        }
    }
}

private enum Metrics {
    /// The design's tile gives the bubble its width, which is what caps a wide answer.
    static let tile: CGFloat = 248.5
    static let frame: CGFloat = 164
    static let plate: CGFloat = 280
    static let padding: CGFloat = 20
}
