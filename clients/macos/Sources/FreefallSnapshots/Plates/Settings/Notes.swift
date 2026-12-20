import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the notes settings page: three apps with their notes.
    static func notesSample() throws -> Guide {
        let guide = try sample()
        guide.notes = [
            AppNote(bundleID: "com.apple.mail", appName: "Mail",
                    text: "Firmá los correos con «Saludos, Ada»."),
            AppNote(bundleID: "com.apple.mail", appName: "Mail",
                    text: "Nunca uses Responder a todos."),
            AppNote(bundleID: "com.figma.Desktop", appName: "Figma",
                    text: "Trabajá siempre en la página «Borradores»."),
            AppNote(bundleID: "com.apple.finder", appName: "Finder",
                    text: "Las capturas van a la carpeta Documentos › Capturas.")
        ]
        return guide
    }
}
