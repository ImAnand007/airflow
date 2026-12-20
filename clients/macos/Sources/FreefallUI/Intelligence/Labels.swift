import FreefallProtocol

enum IntelligenceLabel {
    case expanded, collapsed, pick, paste, code, codeHint, codeError, back, retryLogin, close, keychainError
    case connect, use, active, connected, verify, replace, disconnect, cancel, continueLogin, key, getKey
    case missing, signedOut, quota, invalid, failed, checking, local, configure, services, session, credits, consent
    case advanced, backup, backupNote, model, profile, balanced, fast, precise, limit, limitNote, alert, save, reset
    case complex, visual, recovery, reasoning, adaptive, recover, routingNote, latencyRouting, latencyRoutingNote
    case exhausted, incomplete, account, guide, budget, automatic, recheck, loginNote
    case geminiLive, geminiLiveNote, geminiLiveRequirements
    case catalogUnavailable, recommended, otherModels, textOnly, modelId, recommendedNote
    case conversation, conversationHint, conversationOff, conversationGemini, conversationOpenAI
    case vendors, vendorLocal, vendorKey, vendorReady, vendorUnusable, vendorKeyHint, vendorFreeModel, vendorFreeHint

    var translations: (en: String, es: String) {
        switch self {
        case .expanded: ("Expanded", "Desplegadas")
        case .collapsed: ("Collapsed", "Contraídas")
        case .pick: ("Choose a provider below to enable cloud planning.", "Elegí una cuenta para activar la nube.")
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
        case .routingNote: (
            "Selected providers can receive task context and charge different rates. Learning compares each choice with Flash. Image permissions stay unchanged.",
            "Los proveedores elegidos pueden recibir el contexto y cobrar tarifas distintas. El aprendizaje compara cada opción con Flash. Los permisos de imagen no cambian."
        )
        case .latencyRouting: (
            "Prefer providers with low first-token latency",
            "Preferir proveedores con baja latencia del primer token"
        )
        case .latencyRoutingNote: (
            "OpenRouter may route each request to a provider that starts answering sooner. Total response time still depends on the model and provider.",
            "OpenRouter puede enviar cada pedido a un proveedor que empiece a responder antes. El tiempo total de respuesta sigue dependiendo del modelo y del proveedor."
        )
        case .connect: ("Connect", "Conectar")
        case .use: ("Use account", "Usar cuenta")
        case .active: ("Active", "Activa")
        case .connected: ("Connected", "Conectada")
        case .verify: ("Verify and use", "Verificar y usar")
        case .replace: ("Replace key", "Reemplazar clave")
        case .disconnect: ("Disconnect from Freefall", "Desconectar de Freefall")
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
        case .local: ("Only on this Mac", "Solo en esta Mac")
        case .configure: ("Connect an account", "Conectar una cuenta")
        case .services: ("API keys and credits", "Claves de API y créditos")
        case .session: ("Your subscriptions", "Tus suscripciones")
        case .credits: ("API usage can incur charges. Your key stays in Mac Keychain.",
                        "La API puede generar cargos. Tu clave queda en el llavero de la Mac.")
        case .consent: ("Freefall may send your request and window text. Controls mode reads no page text and sends no images. With Look on in content mode, only API and gateway planners that accept images can receive an unredacted image; subscriptions stay text-only. Audio and private app content stay on this Mac.",
                        "Freefall puede enviar tu pedido y el texto de la ventana. El modo controles no lee texto de página ni envía imágenes. Con Mirar activado en modo contenido, solo los planificadores de API y gateway que aceptan imágenes pueden recibir una imagen sin ocultar datos; las suscripciones siguen siendo solo texto. El audio y el contenido de las apps privadas quedan en esta Mac.")
        case .advanced: ("Advanced options", "Opciones avanzadas")
        case .backup: ("Backup account", "Cuenta de respaldo")
        case .backupNote: ("If the primary hits a usage limit before replying, send the same request to this account. Charges may apply.",
                           "Si la principal alcanza su límite antes de responder, se envía el mismo pedido a esta cuenta. Puede generar cargos.")
        case .model: ("Model", "Modelo")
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
        case .exhausted: ("API budget reached", "Presupuesto de API agotado")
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
        case .catalogUnavailable: (
            "The model list could not be loaded. Reinstall Freefall to restore it.",
            "No se pudo cargar la lista de modelos. Reinstalá Freefall para recuperarla."
        )
        case .recommended: ("Recommended", "Recomendados")
        case .otherModels: ("Other models", "Otros modelos")
        case .textOnly: ("Text only", "Solo texto")
        case .modelId: ("Model ID", "ID del modelo")
        case .recommendedNote: (
            "Suggested starting points. Availability depends on your plan.",
            "Sugerencias para empezar. La disponibilidad depende de tu plan."
        )
        case .conversation: ("Live conversation", "Conversación en vivo")
        case .conversationHint: (
            "Talk back and forth with a live model.", "Hablá de ida y vuelta con un modelo en vivo.")
        case .conversationOff: ("Off", "Apagada")
        case .conversationGemini: ("Gemini", "Gemini")
        case .conversationOpenAI: ("OpenAI", "OpenAI")
        case .vendors: ("Vendors", "Proveedores")
        case .vendorLocal: ("Runs on this Mac", "Corre en esta Mac")
        case .vendorKey: ("Add API key", "Agregar clave de API")
        case .vendorReady: ("Available", "Disponible")
        case .vendorUnusable: ("Not available", "No disponible")
        case .vendorKeyHint: ("Stored in Mac Keychain.", "Queda en el llavero de la Mac.")
        case .vendorFreeModel: ("Other model id", "Otro id de modelo")
        case .vendorFreeHint: ("Type an id that is not listed.", "Escribí un id que no esté en la lista.")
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
