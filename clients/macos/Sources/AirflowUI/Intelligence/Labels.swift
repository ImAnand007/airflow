import AirflowProtocol

enum IntelligenceLabel {
    case paste, code, codeHint, codeError, back, retryLogin, close, keychainError
    case connect, use, connected, verify, replace, disconnect, cancel, continueLogin, key, getKey
    case missing, signedOut, quota, invalid, failed, checking, configure, session, credits, consent, textConsent
    case saveAndUse, uncheckedNote
    case advanced, profile, balanced, fast, precise, limit, limitNote, alert, save, reset
    case complex, visual, recovery, reasoning, adaptive, recover, latencyRouting
    case incomplete, account, guide, budget, automatic, recheck, loginNote
    case geminiLive, geminiLiveNote, geminiLiveRequirements
    case recommended, otherModels, textOnly, modelId, recommendedNote
    case vendorReady, vendorUnusable

    var translations: (en: String, es: String) {
        switch self {
        case .paste: ("Paste", "Pegar")
        case .code: ("Authorization code", "Código de autorización")
        case .codeHint: ("Approve in OpenRouter, then paste the one-time code here.",
                         "Autorizá en OpenRouter y pegá acá el código de un solo uso.")
        case .codeError: ("Couldn’t verify the code. Start again or paste an API key.",
                          "No se pudo verificar el código. Volvé a empezar o pegá una clave de API.")
        case .back: ("Use API key", "Usar clave de API")
        case .retryLogin: ("Check your sign-in or update the official app and retry.",
                           "Revisá tu sesión o actualizá la app oficial y volvé a intentar.")
        case .close: ("Close", "Cerrar")
        case .keychainError: ("Couldn’t save this key in Keychain.", "No se pudo guardar la clave en el llavero.")
        case .complex: ("Complex tasks", "Tareas complejas")
        case .visual: ("Authorized images", "Imágenes autorizadas")
        case .recovery: ("Recovery model", "Modelo de recuperación")
        case .reasoning: ("Use low reasoning effort on these tasks", "Usar razonamiento bajo en estas tareas")
        case .adaptive: ("Learn from verified results on this Mac", "Aprender de resultados verificados en esta Mac")
        case .recover: ("Switch when stuck", "Cambiar de modelo si se traba")
        case .latencyRouting: (
            "Prefer providers with low first-token latency",
            "Preferir proveedores con baja latencia del primer token"
        )
        case .connect: ("Connect", "Conectar")
        case .use: ("Use account", "Usar cuenta")
        case .connected: ("Connected", "Conectada")
        case .verify: ("Verify and use", "Verificar y usar")
        case .replace: ("Replace key", "Reemplazar clave")
        case .disconnect: ("Disconnect from Airflow", "Desconectar de Airflow")
        case .cancel: ("Cancel", "Cancelar")
        case .continueLogin: ("Continue in browser", "Continuar en el navegador")
        case .key: ("Paste your API key", "Pegá tu clave de API")
        case .getKey: ("Get an API key", "Obtener una clave")
        case .missing: ("Installation required", "Requiere instalación")
        case .signedOut: ("Sign in required", "Iniciá sesión")
        case .quota: ("Usage limit reached", "Límite de uso alcanzado")
        case .invalid: ("Check the key and try again.", "Revisá la clave y volvé a intentar.")
        case .failed: ("Couldn’t verify the connection. Try again.", "No se pudo verificar la conexión. Volvé a intentar.")
        case .checking: ("Checking…", "Verificando…")
        case .configure: ("Connect an account", "Conectar una cuenta")
        case .session: ("Your subscriptions", "Tus suscripciones")
        case .credits: ("API usage can incur charges. Your key stays in Mac Keychain.",
                        "La API puede generar cargos. Tu clave queda en el llavero de la Mac.")
        case .consent: ("When a request needs this model, Airflow sends it what you asked and the text of the window in front, and also a picture of that window, with nothing hidden, if the model takes pictures. Those pictures are turned off in Settings > Screen. Audio stays on this Mac unless you start a live conversation, which sends your voice and can send pictures of the window to its provider, also in controls mode.",
                        "Cuando un pedido necesita este modelo, Airflow le manda lo que pediste y el texto de la ventana que está al frente, y también una imagen de esa ventana, sin ocultar nada, si el modelo acepta imágenes. Esas imágenes se apagan en Ajustes > Pantalla. El audio queda en esta Mac, salvo que inicies una conversación en vivo, que manda tu voz y puede mandar imágenes de la ventana a su proveedor, también en modo controles.")
        case .textConsent: ("When a request needs this model, Airflow sends it what you asked and the text of the window in front, never a picture. Audio stays on this Mac unless you start a live conversation, which sends your voice and can send pictures of the window to its provider.",
                            "Cuando un pedido necesita este modelo, Airflow le manda lo que pediste y el texto de la ventana que está al frente, nunca una imagen. El audio queda en esta Mac, salvo que inicies una conversación en vivo, que manda tu voz y puede mandar imágenes de la ventana a su proveedor.")
        case .saveAndUse: ("Save and use", "Guardar y usar")
        case .uncheckedNote: ("This provider cannot tell for free whether a key works. You will know with the first request.",
                              "Este proveedor no puede decir gratis si una clave funciona. Lo vas a saber con el primer pedido.")
        case .advanced: ("Advanced options", "Opciones avanzadas")
        case .profile: ("Priority", "Prioridad")
        case .balanced: ("Balanced", "Equilibrada")
        case .fast: ("Speed", "Velocidad")
        case .precise: ("Precision", "Precisión")
        case .limit: ("Monthly API budget (USD)", "Presupuesto mensual de API (USD)")
        case .limitNote: ("0 disables the limit. Counts API costs from activation, including estimates. A call can exceed the budget. The monthly total survives clearing metrics.",
                          "0 desactiva el límite. Cuenta gastos de API desde la activación, incluidas estimaciones. Una llamada puede superar el límite. Borrar métricas conserva el total mensual.")
        case .alert: ("Show warning at", "Mostrar aviso al")
        case .save: ("Save changes", "Guardar cambios")
        case .reset: ("Saved key", "Clave guardada")
        case .incomplete: ("An API charge is unknown. New calls are paused while the limit is enabled.",
                           "Hay un gasto de API sin confirmar. Se pausaron las llamadas mientras esté activo el límite.")
        case .account: ("Use the AI you already have", "Usá la IA que ya tenés")
        case .guide: ("Installation guide", "Guía de instalación")
        case .budget: ("API budget used", "Presupuesto de API utilizado")
        case .automatic: ("Automatic", "Automático")
        case .recheck: ("Check again", "Volver a verificar")
        case .loginNote: ("Uses the official app’s session. Text only. Your plan limits and any credit charges apply.",
                          "Usa la sesión oficial. Solo texto. Se aplican los límites y posibles cargos de tu plan.")
        case .geminiLive: ("Use experimental Gemini Live (text only)", "Usar Gemini Live experimental (solo texto)")
        case .geminiLiveNote: (
            "Experimental, text only. Audio and video are not uploaded. No automatic fallback and no monthly budget support. Provider charges may apply.",
            "Experimental, solo texto. No se sube audio ni video. Sin respaldo automático ni soporte de presupuesto mensual. El proveedor puede generar cargos."
        )
        case .geminiLiveRequirements: (
            "To enable it, choose the Automatic model, no backup account, and a monthly budget of 0.",
            "Para activarlo, elegí el modelo Automático, ninguna cuenta de respaldo y un presupuesto mensual de 0."
        )
        case .recommended: ("Recommended", "Recomendados")
        case .otherModels: ("Other models", "Otros modelos")
        case .textOnly: ("Text only", "Solo texto")
        case .modelId: ("Model ID", "ID del modelo")
        case .recommendedNote: (
            "Suggested starting points. Availability depends on your plan.",
            "Sugerencias para empezar. La disponibilidad depende de tu plan."
        )
        case .vendorReady: ("Key stored", "Clave guardada")
        case .vendorUnusable: ("No key", "Sin clave")
        }
    }
}

extension Strings {
    func intelligence(_ label: IntelligenceLabel) -> String {
        let pair = label.translations
        return spanish ? pair.es : pair.en
    }

    func connection(_ state: ConnectionState?, account: Account) -> String {
        switch state {
        case .connected: intelligence(.connected)
        case .signedOut: intelligence(.signedOut)
        case .missing: account.requiresKey ? intelligence(.connect) : intelligence(.missing)
        case .unverified: account.requiresKey ? intelligence(.reset) : intelligence(.connect)
        case .quota: intelligence(.quota)
        case .invalid: intelligence(.invalid)
        case .failed: intelligence(.failed)
        case nil: intelligence(.checking)
        }
    }
}
