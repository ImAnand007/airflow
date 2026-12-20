import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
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
}
