import AirflowCore
import AirflowProtocol
import AirflowSetup
import AirflowUI
import SwiftUI

extension Gallery {
    static func panels() throws {
        try renderPanelRest()
        try renderPanelSpent()
        try renderPanelNeedsModel()
        try renderPanelWorking()
        try renderPanelGuiding()
        try renderPanelLive()
        try renderPanelWarning()
        try renderPanelDownload()
        try renderPanelPermission()
    }

    private static func renderPanelRest() throws {
        let guide = try panelSample()
        let start = ContinuousClock.now
        guide.status.apply(.state(.listening), at: start)
        guide.status.apply(try decode(transcript("Abrí Wikipedia")))
        guide.status.apply(.state(.idle), at: start + .milliseconds(200))
        try render(Panel(guide), "panel-rest")
    }

    private static func renderPanelNeedsModel() throws {
        let guide = try panelSample()
        guide.status.apply(.state(.thinking))
        guide.status.apply(try decode(transcript("Ordená mis fotos por año")))
        guide.status.apply(try decode(
            #"{"v":1,"type":"error","message":"this goal needs a planner","fatal":false,"reason":"needs_model"}"#))
        guide.status.apply(.state(Activity(.idle, failed: true)))
        try render(Panel(guide), "panel-model")
    }

    private static func renderPanelSpent() throws {
        let guide = try panelSample()
        let start = ContinuousClock.now
        let spent = Spent(model: "deepseek/deepseek-v4.1-flash-1214:nitro", costUsd: 0.012)
        guide.status.apply(.state(.listening), at: start)
        guide.status.apply(try decode(transcript("Pasá las facturas de noviembre a la carpeta Contador")))
        guide.status.apply(.state(Activity(.idle, spent: spent)), at: start + .seconds(14))
        try render(Panel(guide), "panel-spent")
    }

    private static func renderPanelWorking() throws {
        let guide = try panelSample()
        guide.status.apply(.state(.acting))
        guide.status.apply(try decode(transcript("Abrí Ajedrez y mové el peón de rey")))
        for line in actions(["Abrir Ajedrez", "Mover el peón de e2 a e4", "Comprobar que quedó hecho"],
                            app: "Ajedrez") {
            guide.status.apply(try decode(line))
        }
        try render(Panel(guide), "panel-working")
    }

    private static func renderPanelGuiding() throws {
        let guide = try panelSample(mode: "guide")
        guide.status.apply(.state(.acting))
        guide.status.apply(try decode(transcript("¿Cómo exporto esto a PDF?")))
        for line in actions(["Abrí el menú Archivo", "Elegí Exportar a…", "Marcá PDF y guardá"],
                            app: "Preview") {
            guide.status.apply(try decode(line))
        }
        try render(Panel(guide), "panel-guiding")
    }

    private static func renderPanelLive() throws {
        let guide = try panelSample(conversation: "gemini")
        guide.status.apply(.state(.listening))
        guide.status.apply(try decode(transcript("Buscame vuelos a Bariloche para marzo")))
        guide.status.apply(try decode(
            #"{"v":1,"type":"answer","text":"Abro el buscador y los ordeno por precio.","lang":"es"}"#))
        try render(Panel(guide), "panel-live")
    }

    private static func renderPanelWarning() throws {
        let guide = try panelSample()
        let message = "No puedo ver la pantalla. Sigo con los nombres de los controles, "
            + "pero voy a ciegas en lo dibujado."
        guide.status.apply(try decode(#"{"v":1,"type":"warning","message":"\#(message)"}"#))
        try render(Panel(guide), "panel-warning")
    }

    private static func renderPanelDownload() throws {
        let guide = try panelSample()
        guide.status.apply(try decode(
            #"{"v":1,"type":"download","name":"Bajando el modelo de voz","done":420000000,"total":667000000}"#))
        guide.progressSample = ProgressSummary(fraction: 0.63, title: "Bajando el modelo de voz · 63 %",
                                               size: "420 de 667 MB", remaining: "quedan 2 min")
        try render(Panel(guide), "panel-download")
    }

    private static func renderPanelPermission() throws {
        let guide = try panelSample()
        guide.microphone = false
        guide.accessibility = false
        guide.inputMonitoring = false
        guide.status.apply(try decode(
            #"{"v":1,"type":"permissions","accessibility":"denied","microphone":"denied","screen_recording":"granted","automation":"denied"}"#))
        try render(Panel(guide), "panel-permission")
    }

    private static func panelSample(mode: String = "act", conversation: String = "off") throws -> Guide {
        let guide = Guide(setup: Setup(source: .development, root: directory), strings: strings)
        guide.status.apply(try decode(ready(mode: mode, conversation: conversation)))
        guide.status.apply(.state(.idle))
        guide.microphone = true
        guide.accessibility = true
        guide.inputMonitoring = true
        return guide
    }

    private static func ready(mode: String, conversation: String) -> String {
        """
        {"v":1,"type":"ready","core_version":"1","settings":{"language":"auto","activation":"hold",\
        "hold_key":"right_option","cloud":"auto","account":"key:deepseek/deepseek-v4.1-flash-1214",\
        "background":true,"show_targets":true,"look":true,"mode":"\(mode)",\
        "speak_replies":true,"conversation":"\(conversation)","look_always":true},\
        "languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":true}}
        """
    }

    private static func transcript(_ text: String) -> String {
        #"{"v":1,"type":"transcript","text":"\#(text)","lang":"es","final":true}"#
    }

    /// One step of a three step plan: the first done, the second running, the third still to come.
    private static func actions(_ descriptions: [String], app: String) -> [String] {
        let statuses = ["done", "working", "pending"]
        return descriptions.enumerated().map { index, description in
            #"{"v":1,"type":"action","line":"press","status":"\#(statuses[index])","description":"\#(description)","app":"\#(app)","step":\#(index + 1),"of":\#(descriptions.count)}"#
        }
    }
}
