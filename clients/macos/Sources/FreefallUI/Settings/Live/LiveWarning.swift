import FreefallProtocol

enum LiveWarningCode: String, CaseIterable, Sendable {
    case key = "live.key"
    case permission = "live.permission"
    case device = "live.device"
    case connection = "live.connection"
    case timeout = "live.timeout"
    case auth = "live.auth"
    case quota = "live.quota"
    case setup = "live.setup"
    case session = "live.session"

    var phrase: Phrase {
        switch self {
        case .key:
            Phrase("Add the provider key in Providers, then retry.",
                   "Agregá la clave del proveedor en Proveedores y reintentá.")
        case .permission:
            Phrase("Allow the microphone, then retry.",
                   "Permití el micrófono y reintentá.")
        case .device:
            Phrase("Check the microphone in this Mac's sound settings, then retry.",
                   "Revisá el micrófono en los ajustes de sonido de esta Mac y reintentá.")
        case .connection:
            Phrase("Check the internet connection, then retry.",
                   "Revisá la conexión a internet y reintentá.")
        case .timeout:
            Phrase("The provider did not answer in time. Retry in a moment.",
                   "El proveedor no respondió a tiempo. Reintentá en un momento.")
        case .auth:
            Phrase("The provider rejected the key. Replace it in Providers, then retry.",
                   "El proveedor rechazó la clave. Reemplazala en Proveedores y reintentá.")
        case .quota:
            Phrase("The provider is rate limiting requests or the account has no quota left. "
                       + "Wait a moment and retry, or check Providers.",
                   "El proveedor está limitando pedidos o la cuenta no tiene cuota disponible. "
                       + "Esperá un momento y reintentá, o revisá Proveedores.")
        case .setup:
            Phrase("The provider rejected this live conversation configuration or does not support it. "
                       + "Check Providers, then retry.",
                   "El proveedor rechazó esta configuración de la conversación en vivo o no la admite. "
                       + "Revisá Proveedores y reintentá.")
        case .session:
            Phrase("The live conversation ended. Retry or choose Off.",
                   "La conversación en vivo terminó. Reintentá o elegí Apagada.")
        }
    }

    var offersProviders: Bool {
        switch self {
        case .key, .auth, .quota: true
        case .permission, .device, .connection, .timeout, .setup, .session: false
        }
    }
}

enum LiveWarnings {
    private static let legacyCodes: [String: LiveWarningCode] = [
        "the live conversation needs an API key in the keychain: it was not started": .key,
        "the microphone is not allowed: the live conversation was not started": .permission,
        "the microphone could not be opened: the live conversation was not started": .device,
        "the live conversation could not be opened: it was not started": .connection,
        "the live conversation failed and was stopped": .session,
        "the microphone stopped delivering audio. Check the input device and start listening again": .device,
    ]

    static func code(for warning: String) -> LiveWarningCode? {
        LiveWarningCode(rawValue: warning) ?? legacyCodes[warning]
    }

    static func genericFailure(_ strings: Strings) -> String {
        strings(Phrase("The live conversation could not start. Retry, choose Off, or check Providers.",
                       "No se pudo iniciar la conversación en vivo. Reintentá, elegí Apagada o revisá Proveedores."))
    }

    static func inlineReason(for warning: String?, strings: Strings) -> String {
        guard let warning, let code = code(for: warning) else {
            return genericFailure(strings)
        }

        return strings(code.phrase)
    }

    static func isLiveWarning(_ warning: String) -> Bool {
        code(for: warning) != nil
    }

    static func offersProviders(for warning: String?) -> Bool {
        guard let warning, let code = code(for: warning) else { return true }

        return code.offersProviders
    }
}

extension Strings {
    func liveWarning(for warning: String) -> String {
        guard let code = LiveWarnings.code(for: warning) else { return warning }

        return self(code.phrase)
    }

    func liveMissingKeyReason(for conversation: Conversation) -> String {
        switch conversation {
        case .gemini:
            self(Phrase("The Google Gemini key is missing. Add it in Providers to start the live conversation.",
                        "Falta la clave de Google Gemini. Agregala en Proveedores para iniciar la conversación en vivo."))
        case .openai:
            self(Phrase("The OpenAI key is missing. Add it in Providers to start the live conversation.",
                        "Falta la clave de OpenAI. Agregala en Proveedores para iniciar la conversación en vivo."))
        case .off:
            self(Phrase("Choose a provider to start the live conversation.",
                        "Elegí un proveedor para iniciar la conversación en vivo."))
        }
    }

    var liveServiceOffNotice: String {
        self(Phrase("Freefall is off. Turn it on to use the live conversation.",
                    "Freefall está apagado. Encendelo para usar la conversación en vivo."))
    }

    var liveTurnFreefallOnTitle: String {
        self(Phrase("Turn Freefall on", "Encender Freefall"))
    }

    var liveOpenProvidersTitle: String {
        self(Phrase("Open Providers", "Abrir Proveedores"))
    }

    var liveHowToNotice: String {
        self(Phrase("To start, turn Freefall on and choose a provider. "
                        + "Choose Off to stop and return to normal activation.",
                    "Para empezar, encendé Freefall y elegí un proveedor. "
                        + "Elegí Apagada para cortar y volver a la activación normal."))
    }

    var livePrivacyNotice: String {
        self(Phrase("While it is on, your voice and pictures of the screen go to the provider you choose.",
                    "Mientras está encendida, tu voz y las imágenes de la pantalla van al proveedor que elijas."))
    }
}
