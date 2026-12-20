import FreefallCore
import FreefallProtocol
import FreefallSetup
import Foundation

/// Interface language, independent of recognition preferences.
public struct Strings: Sendable {
    let spanish: Bool

    /// Prefer the same language for release titles as for the surrounding interface.
    public func title(_ item: Manifest.Item) -> String {
        item.title[spanish ? "es" : "en"] ?? item.id
    }

    /// Uses English when the system language is unsupported.
    public init(language: String) {
        spanish = Locale(identifier: language).language.languageCode?.identifier == "es"
    }

    /// Chooses the localized label.
    public func text(_ label: Label) -> String {
        let pair = label.translations
        return spanish ? pair.es : pair.en
    }

    /// Labels and format parameters used by the app.
    public enum Label: Sendable {
        /// Menu commands.
        case start, stop, cancel, settings, quit
        /// Preferences.
        case language, activation, account, key, automatic, apiKey, none
        /// Listening modes.
        case hold, wake, always, holdHint(String), right(String)
        /// Activity descriptions.
        case loading, idle, listening, thinking, acting, stopped
        /// Setup and permission rows.
        case setup, accessibility, inputMonitoring, inputMonitoringPurpose, microphone, recording
        case refresh, complete, downloads
        case welcome, introduction, permissions, granted, needed, allow, planner, privacy
        case talk, option, examples, escape, readyHint, back, next, finish
        case pause, paused, resume, retry, installed, required, verifying, unpacking
        case progress(String, String), remaining(String), problem(SetupIssue)
        /// Decisions and errors.
        case yes, no, invalid, disconnected, missing, launchFailed

        fileprivate var translations: (en: String, es: String) {
            switch self {
            case .start: ("Start", "Empezar")
            case .stop: ("Stop", "Frenar")
            case .cancel: ("Cancel command", "Cancelar comando")
            case .settings: ("Settings", "Ajustes")
            case .quit: ("Quit", "Salir")
            case .language: ("Language", "Idioma")
            case .activation: ("Activation", "Activación")
            case .account: ("Account", "Cuenta")
            case .key: ("Hold key", "Tecla para hablar")
            case .automatic: ("Automatic", "Automático")
            case .apiKey: ("API key", "Clave de API")
            case .none: ("None", "Ninguna")
            case .hold: ("Hold a key", "Mantener una tecla")
            case .wake: ("Wake phrase", "Frase de activación")
            case .always: ("Always listening", "Escuchar siempre")
            case .holdHint(let key): ("Hold \(key) and speak", "Mantené \(key) y hablá")
            case .right(let symbol): ("right \(symbol)", "\(symbol) derecha")
            case .loading: ("Loading…", "Cargando…")
            case .idle: ("Ready", "Listo")
            case .listening: ("Listening…", "Escuchando…")
            case .thinking: ("Thinking…", "Pensando…")
            case .acting: ("Working…", "En acción…")
            case .stopped: ("Stopped", "Frenado")
            case .setup: ("How to use", "Cómo se usa")
            case .welcome: ("Welcome to Freefall", "Te damos la bienvenida a Freefall")
            case .introduction:
                ("Freefall lets you control your Mac by voice, and your audio stays on this Mac.",
                 "Con Freefall controlás tu Mac con la voz y el audio se queda en esta Mac.")
            case .permissions: ("Permissions", "Permisos")
            case .granted: ("Granted", "Concedido")
            case .needed: ("Not allowed", "Sin permiso")
            case .allow: ("Allow", "Permitir")
            case .planner: ("Intelligence", "Inteligencia")
            case .privacy:
                ("For complex requests, Freefall can send text to a planner. Turn on Only on this Mac to keep planning here.",
                 "Para pedidos complejos, Freefall puede enviar texto a un planificador. Activá Solo en esta Mac para planificar acá.")
            case .talk: ("Talk to Freefall", "Hablá con Freefall")
            case .option: ("Hold the right Option (⌥) key and speak.", "Mantené apretada la tecla Opción (⌥) derecha y hablá.")
            case .examples:
                ("“Open Notes”\n“Show me Downloads”\n“Search for flights to Lima”",
                 "“Abrí Notas”\n“Mostrame Descargas”\n“Buscá vuelos a Lima”")
            case .escape: ("Press Escape twice to stop everything.", "Tocá Escape dos veces para frenar todo.")
            case .readyHint: ("Choose Start in the menu bar to begin.", "Elegí Empezar en la barra de menús.")
            case .back: ("Back", "Atrás")
            case .next: ("Continue", "Continuar")
            case .finish: ("Done", "Terminar")
            case .pause: ("Pause", "Pausar")
            case .paused: ("Paused", "En pausa")
            case .resume: ("Resume", "Reanudar")
            case .retry: ("Retry", "Reintentar")
            case .installed: ("Local models ready", "Modelos locales listos")
            case .required: ("Essentials installed", "Ya se instaló lo necesario")
            case .verifying: ("Verifying", "Verificando")
            case .unpacking: ("Unpacking", "Descomprimiendo")
            case .progress(let done, let total): ("\(done) of \(total) MB", "\(done) de \(total) MB")
            case .remaining(let time): ("\(time) left", "quedan \(time)")
            case .problem(let issue): Self.describe(issue)
            case .accessibility: ("Accessibility", "Accesibilidad")
            case .inputMonitoring: ("Input Monitoring", "Monitorización de entrada")
            case .inputMonitoringPurpose:
                ("To watch the stop shortcut and the hold key when you hold to talk.",
                 "Para detectar el atajo de frenar y la tecla para hablar cuando mantenés para hablar.")
            case .microphone: ("Microphone", "Micrófono")
            case .recording: ("Screen Recording", "Grabación de pantalla")
            case .refresh: ("Check permissions", "Revisar permisos")
            case .complete: ("Permissions granted", "Permisos concedidos")
            case .downloads: ("Downloading models", "Descargando modelos")
            case .yes: ("Yes", "Sí")
            case .no: ("No", "No")
            case .invalid: ("Invalid core message", "Mensaje del núcleo no válido")
            case .disconnected: ("Core disconnected", "Se desconectó el núcleo")
            case .missing: ("Freefall runtime not found", "No se encontró el entorno de Freefall")
            case .launchFailed: ("Could not start Freefall", "No se pudo iniciar Freefall")
            }
        }

        private static func describe(_ issue: SetupIssue) -> (String, String) {
            switch issue {
            case .manifest: ("Invalid release or address", "Versión o dirección no válida")
            case .offline: ("Offline. Reconnect and retry.", "Sin conexión. Volvé a conectarte y reintentá.")
            case .network: ("Could not connect to the server", "No se pudo conectar al servidor")
            case .hash: ("SHA-256 mismatch. Download deleted.", "El SHA-256 no coincide. Se borró la descarga.")
            case .size: ("Incorrect download size", "Tamaño de descarga incorrecto")
            case .unpack: ("Could not unpack the archive", "No se pudo descomprimir el archivo")
            case .storage: ("Could not install on disk", "No se pudo instalar en el disco")
            case .space(let bytes): Self.shortfall(ByteCountFormatter.string(fromByteCount: bytes, countStyle: .file))
            case .http(let code): ("Download failed (HTTP \(code))", "Falló la descarga (HTTP \(code))")
            }
        }

        private static func shortfall(_ amount: String) -> (String, String) {
            ("Free another \(amount) to continue", "Liberá \(amount) más para continuar")
        }
    }

    func name(_ key: HoldKey) -> String {
        switch key {
        case .option: text(.right("⌥"))
        case .command: text(.right("⌘"))
        case .control: text(.right("⌃"))
        case .fn: "fn"
        default: key.rawValue.uppercased()
        }
    }

    func name(_ language: String) -> String {
        if language == "auto" { return text(.automatic) }

        for locale in [Locale(identifier: spanish ? "es_AR" : "en"), Locale.current] {
            if let name = locale.localizedString(forLanguageCode: language) {
                return name.capitalized(with: locale)
            }
        }

        return language
    }

    func name(_ activation: Activation) -> String {
        switch activation {
        case .hold: text(.hold)
        case .wake: text(.wake)
        case .always: text(.always)
        }
    }

    func name(_ account: Account) -> String {
        switch account {
        case .auto: text(.automatic)
        case .claude: "Claude"
        case .chatgpt: "ChatGPT"
        case .key: "OpenRouter"
        case .gemini: "Gemini"
        case .vercel: "Vercel AI Gateway"
        case .none: text(.none)
        default: account.rawValue
        }
    }
}
