import Foundation

extension SettingsPage {
    /// Words a person may type to find the page, beyond its title.
    var keywords: [Phrase] {
        switch self {
        case .general:
            [Phrase("language hold key wake phrase always listening login permissions microphone accessibility",
                    "idioma tecla hablar frase escucho siempre iniciar sesión permisos micrófono accesibilidad"),
             Phrase("input monitoring screen recording", "monitorización de entrada grabación de pantalla")]
        case .profile: [Phrase("name email username phone forms", "nombre correo usuario teléfono formularios")]
        case .notes: [Phrase("instructions apps", "instrucciones apps")]
        case .routines: [Phrase("saved tasks run repeat", "guardadas tareas ejecutar repetir")]
        case .learned: [Phrase("skills ready-made share export import", "habilidades incluidas compartir exportar importar")]
        case .behavior:
            [Phrase("mode act guide background targets speak replies spending limit cost request",
                    "modo actuar guiar segundo plano mostrar tocar decir respuestas límite gasto costo pedido")]
        case .screen: [Phrase("picture image look verify check result judge", "imagen mirar verificación comprobar resultado")]
        case .privacy: [Phrase("history clear what leaves this mac", "historial borrar qué sale de esta mac")]
        case .account: [Phrase("planner model priority budget fallback", "planificador modelo prioridad presupuesto respaldo")]
        case .providers: [Phrase("api key subscription openrouter ollama", "clave api suscripción openrouter ollama")]
        case .live: [Phrase("gemini live openai realtime", "gemini live openai realtime en vivo")]
        case .models: [Phrase("download voice selector memory updates", "bajar voz selector memoria actualizaciones")]
        case .usage: [Phrase("metrics commands cost export csv", "métricas comandos gasto exportar csv")]
        case .about: [Phrase("version licenses tour mcp", "versión licencias recorrido mcp")]
        }
    }

    /// Whether the page answers a search, ignoring case and accents.
    func matches(_ query: String, strings: Strings) -> Bool {
        let needle = Self.folded(query)
        guard !needle.isEmpty else { return true }

        return ([title, hint] + keywords).contains { Self.folded(strings($0)).contains(needle) }
    }

    private static func folded(_ text: String) -> String {
        text.trimmingCharacters(in: .whitespaces)
            .folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil)
    }
}
