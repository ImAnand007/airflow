import Foundation

enum UsageLabel: Hashable {
    case period(UsagePeriod), route(UsageRoute), dates, refresh, enabled, clear, confirm, cancel, export, exportFailed
    case failed, empty, emptyHint, paused, privacy, commands, firstAction, apiCost, onDevice, speech, activity, models
    case actions, images, errors, cancelled, calls, median, p95, firstToken, partial, cost, subscription, unknown
    case verified, complex, visual, recovery
    case pending, monthly, warning, remaining
    case input, output, cached, reasoning, costHint, noCharges, minutes, local, total, speechModel

    var translations: (en: String, es: String) {
        switch self {
        case .verified: ("Verified successes by model", "Éxitos verificados por modelo")
        case .complex: ("Complex tasks", "Tareas complejas")
        case .visual: ("Visual tasks", "Tareas visuales")
        case .recovery: ("Recovery", "Recuperación")
        case .period(.today): ("Today", "Hoy")
        case .period(.week): ("7 days", "7 días")
        case .period(.month): ("30 days", "30 días")
        case .period(.all): ("All time", "Todo")
        case .route(.rules): ("Rules & memory", "Reglas y memoria")
        case .route(.local): ("Local models", "Modelos locales")
        case .route(.cloud): ("Cloud", "Nube")
        case .pending: ("Waiting for the cost of a call.", "Falta confirmar el costo de una llamada.")
        case .monthly: ("Monthly API budget", "Presupuesto mensual de API")
        case .warning: ("Budget warning", "Aviso de presupuesto")
        case .remaining: ("Remaining", "Disponible")
        case .dates: ("Period", "Período")
        case .refresh: ("Refresh", "Actualizar")
        case .enabled: ("Record usage on this Mac", "Registrar el uso en esta Mac")
        case .clear: ("Clear all metrics", "Borrar todas las métricas")
        case .confirm: ("Delete usage for all dates? This cannot be undone.",
                        "¿Borrar las métricas de todas las fechas? No se puede deshacer.")
        case .cancel: ("Cancel", "Cancelar")
        case .export: ("Export CSV", "Exportar CSV")
        case .exportFailed: ("Couldn’t export the file.", "No se pudo exportar el archivo.")
        case .failed: ("Couldn’t access usage on this Mac.", "No se pudo acceder a las métricas de esta Mac.")
        case .empty: ("No activity in this period", "Sin actividad en este período")
        case .emptyHint: ("Your usage will appear here after your first command.",
                          "Las métricas van a aparecer acá después de tu primer comando.")
        case .paused: ("Usage recording is paused.", "El registro de uso está en pausa.")
        case .privacy: ("Metrics exclude audio, transcripts and screenshots.",
                        "Las métricas excluyen audio, transcripciones y capturas.")
        case .commands: ("Commands", "Comandos")
        case .firstAction: ("First action", "Primera acción")
        case .apiCost: ("Est. API spend", "Gasto API estimado")
        case .onDevice: ("On this Mac", "En esta Mac")
        case .speech: ("Voice", "Voz")
        case .activity: ("Daily commands", "Comandos por día")
        case .models: ("By model", "Por modelo")
        case .actions: ("Actions", "Acciones")
        case .images: ("Images sent", "Imágenes enviadas")
        case .errors: ("Errors", "Errores")
        case .cancelled: ("Interrupted", "Interrupciones")
        case .calls: ("Calls", "Llamadas")
        case .median: ("Median", "Mediana")
        case .p95: ("95th percentile", "Percentil 95")
        case .firstToken: ("First token", "Primer token")
        case .partial: ("Partial", "Parcial")
        case .cost: ("Reported cost", "Costo informado")
        case .subscription: ("Subscription", "Suscripción")
        case .unknown: ("Unavailable", "Sin datos")
        case .input: ("Input tokens", "Tokens de entrada")
        case .output: ("Output tokens", "Tokens de salida")
        case .cached: ("Cached tokens", "Tokens en caché")
        case .reasoning: ("Reasoning tokens", "Tokens de razonamiento")
        case .costHint: ("API spend includes estimates and excludes subscriptions.",
                         "El gasto de API incluye estimaciones y excluye las suscripciones.")
        case .noCharges: ("No API calls", "Sin llamadas")
        case .minutes: ("Minutes", "Minutos")
        case .local: ("Local", "Local")
        case .total: ("Total time", "Tiempo total")
        case .speechModel: ("Transcription", "Transcripción")
        }
    }
}

extension Strings {
    func usage(_ key: UsageLabel) -> String {
        spanish ? key.translations.es : key.translations.en
    }

    func provider(_ source: UsageSource) -> String {
        switch source.provider {
        case "local": usage(source.kind == .speech ? .speechModel : .local)
        case "openrouter": "OpenRouter"
        case "claude": "Claude"
        case "chatgpt": "ChatGPT"
        case "gemini": "Gemini"
        case "vercel": "Vercel AI Gateway"
        default: source.provider
        }
    }

    func duration(_ milliseconds: Double?) -> String {
        guard let milliseconds else { return usage(.unknown) }
        if milliseconds < 1_000 {
            return milliseconds.formatted(.number.precision(.fractionLength(0))) + " ms"
        }
        return (milliseconds / 1_000).formatted(.number.precision(.fractionLength(0...2))) + " s"
    }

    func amount(_ charge: UsageMeasure<Double>, of count: Int) -> String {
        guard count > 0 else { return usage(.noCharges) }
        guard let cost = charge.sum else { return usage(.unknown) }
        let amount = cost.formatted(.currency(code: "USD").precision(.fractionLength(2...6)))
        return count == charge.count ? amount : amount + " · " + usage(.partial)
    }

    func tokens(_ measure: UsageMeasure<Int>, of count: Int) -> String {
        guard let sum = measure.sum else { return usage(.unknown) }
        return count == measure.count ? sum.formatted() : sum.formatted() + " · " + usage(.partial)
    }
}
