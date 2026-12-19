import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

/// ImageRenderer has no window behind its material to blur, so every plate uses the neutral desk.
@main @MainActor struct Gallery {
    enum RenderError: Error { case font, image(String), event }
    static let directory = URL(filePath: #filePath).deletingLastPathComponent()
        .appending(path: "../../build/snapshots").standardizedFileURL
    static let strings = Strings(language: "es")

    static func main() throws {
        guard Design.registerFont() else { throw RenderError.font }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        for size in [22, 28, 72, 96] { try render(Logo(CGFloat(size)), "cloud-\(size)", padding: 0) }
        try bubbles()
        try welcome()
        try panels()
        try settings()
    }

    static func render(_ view: some View, _ name: String, padding: CGFloat = 60) throws {
        let plate = view.padding(padding).background(Design.desk)
            .environment(\.snapshot, true).environment(\.colorScheme, .light)
        let renderer = ImageRenderer(content: plate)
        renderer.scale = 2
        guard let image = renderer.cgImage,
              let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else {
            throw RenderError.image(name)
        }
        try png.write(to: directory.appending(path: name + ".png"), options: .atomic)
        print(name + ".png")
    }

    static func bubbles() throws {
        let states: [(String, FreefallUI.Message)] = [
            ("rest", .rest("Mantené ⌥ para hablar")), ("listening", .listening("abrí Chrome y andá a…")),
            ("thinking", .thinking("Pensando…")), ("acting", .acting("Abriendo Wikipedia", "2 de 3")),
            ("confirm", .question("¿Envío esto?", "Botón «Enviar» en Mail")),
            ("answer", .answer("El Aconcagua mide 6.961 metros.")), ("done", .done("Listo")),
            ("error", .failure("No encontré el botón «Exportar» en esta ventana.")),
            ("stopped", .stopped("Frenado")), ("password", .password("entrá con la clave •••")),
            ("private", .privacy("Esta página es privada. La resuelvo solo acá.")),
            ("background", .background("Sigue en Chrome", "4 de 6"))
        ]
        for (name, message) in states {
            let bubble = Bubble(message, strings: strings, compact: true) { _ in }
            try render(bubble.frame(maxWidth: Design.bubbleWidth).frame(width: 280, height: 164), "bubble-" + name, padding: 20)
        }
        var looking = Bubble(.acting("Apretando la cruz negra", "1 de 2"), strings: strings, compact: true) { _ in }
        looking.looked = Looked(app: "Figma", surface: true)
        try render(looking.frame(maxWidth: Design.bubbleWidth).frame(width: 280, height: 164), "bubble-looked", padding: 20)
    }

    static func sample() throws -> Guide {
        let guide = Guide(setup: Setup(source: .development, root: directory), strings: strings)
        let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","background":false,"show_targets":true,"look":false,"private_apps":["com.tinyspeck.slackmacgap"],"private_sites":["example.com"]},"languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":false}}"#
        guide.status.apply(try decode(ready))
        guide.status.apply(.state(.idle))
        guide.microphone = true
        guide.accessibility = true
        guide.inputMonitoring = true
        return guide
    }

    static func decode(_ record: String) throws -> CoreMessage {
        guard let message = try CoreMessage.decode(line: Data(record.utf8)) else { throw RenderError.event }
        return message
    }

    static func welcome() throws {
        for step in 0..<6 {
            let percent = [12, 30, 52, 74, 91, 100][step]
            for done in [false, true] {
                let guide = try sample()
                guide.practice.step = step
                guide.practice.completed.formUnion(0..<step)
                if done { guide.practice.completed.insert(step) }
                guide.practice.accepted = true
                guide.microphone = step > 0 || done
                guide.accessibility = guide.microphone
                guide.inputMonitoring = guide.microphone
                let title = step == 5 ? strings.text(.installed) : "Bajando lo necesario · \(percent) %"
                guide.progressSample = ProgressSummary(fraction: Double(percent) / 100, title: title,
                    size: "", remaining: step == 5 ? "" : "quedan \(5 - step) min")
                let name = "welcome-\(step + 1)"
                let showsClip = !done && OnboardingClip.forStep(step) != nil
                if showsClip { try render(Welcome(guide), name + "-clip") }
                guide.practice.started.insert(step)
                try render(Welcome(guide), name + (done ? "-done" : ""))
                if step == 3 && done {
                    guide.practice.accepted = false
                    try render(Welcome(guide), name + "-no")
                }
                if [1, 2].contains(step) && !done {
                    guide.practice.hold(true)
                    try render(Welcome(guide), name + "-holding")
                }
            }
        }
    }

    static func panels() throws {
        let guide = try sample()
        let start = ContinuousClock.now
        guide.status.apply(.state(.listening), at: start)
        guide.status.apply(try decode(#"{"v":1,"type":"transcript","text":"Abrí Wikipedia","lang":"es","final":true}"#))
        guide.status.apply(.state(.idle), at: start + .milliseconds(400))
        try render(Panel(guide), "panel-rest")
        guide.status.apply(.state(.acting))
        guide.status.apply(try decode(#"{"v":1,"type":"transcript","text":"Buscá vuelos a Bariloche y abrí el primero","lang":"es","final":true}"#))
        guide.status.apply(try decode(#"{"v":1,"type":"action","line":"Buscar en el navegador","status":"done","description":"Buscando en el navegador","app":"Google Chrome","step":1,"of":3}"#))
        guide.status.apply(try decode(#"{"v":1,"type":"action","line":"Abrir el primer resultado","status":"working","description":"Abriendo el primer resultado","app":"Google Chrome","step":2,"of":3}"#))
        try render(Panel(guide), "panel-working")
        guide.status.apply(.state(.idle))
        guide.status.apply(.historyCleared(HistorySummary(entries: 4)))
        guide.progressSample = ProgressSummary(fraction: 0.63, title: "Bajando el modelo de voz · 63 %",
                                               size: "472 de 749 MB", remaining: "quedan 2 min")
        try render(Panel(guide), "panel-download")
        let asking = try sample()
        asking.microphone = false
        asking.accessibility = false
        asking.inputMonitoring = false
        asking.status.apply(try decode(#"{"v":1,"type":"permissions","accessibility":"denied","microphone":"denied","screen_recording":"granted","automation":"denied"}"#))
        try render(Panel(asking), "panel-permission")
    }

    static func settings() throws {
        let guide = try sample()
        guide.profile = Profile("name: Ada Prueba\nemail: ada.prueba@example.com\nusername: adaprueba\n")
        guide.modelSamples = [ModelRow("Motor", size: "140 MB", installed: true),
                              ModelRow("Voz", size: "749 MB", installed: true),
                              ModelRow("Selector", size: "616 MB · elige qué apretar", installed: true),
                              ModelRow("Segunda escucha", size: "Opcional · mejora frases difíciles", installed: false)]
        for (index, name) in ["general", "planner", "privacy", "profile", "models", "usage", "about"].enumerated() {
            guide.tab = index
            try render(Preferences(guide), "settings-" + name)
        }
    }
}
