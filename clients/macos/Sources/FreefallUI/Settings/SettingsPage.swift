/// Every page of the settings window, in the order the sidebar lists them.
package enum SettingsPage: String, CaseIterable, Hashable, Sendable {
    case general, profile, notes, routines, learned
    case behavior, screen, privacy
    case account, providers, live
    case models, usage, about

    /// The sidebar headings and the pages under each.
    enum Group: CaseIterable {
        case you, work, intelligence, mac

        var title: Phrase {
            switch self {
            case .you: Phrase("You", "Vos")
            case .work: Phrase("How I work", "Cómo trabajo")
            case .intelligence: Phrase("Intelligence", "Inteligencia")
            case .mac: Phrase("This Mac", "Esta Mac")
            }
        }

        var pages: [SettingsPage] {
            switch self {
            case .you: [.general, .profile, .notes, .routines, .learned]
            case .work: [.behavior, .screen, .privacy]
            case .intelligence: [.account, .providers, .live]
            case .mac: [.models, .usage, .about]
            }
        }
    }

    var title: Phrase {
        switch self {
        case .general: Phrase("General", "General")
        case .profile: Phrase("Your details", "Tus datos")
        case .notes: Phrase("Notes per app", "Notas por app")
        case .routines: Phrase("Routines", "Rutinas")
        case .learned: Phrase("Learned", "Aprendido")
        case .behavior: Phrase("Behavior", "Comportamiento")
        case .screen: Phrase("Screen", "Pantalla")
        case .privacy: Phrase("Privacy", "Privacidad")
        case .account: Phrase("Account and model", "Cuenta y modelo")
        case .providers: Phrase("Providers", "Proveedores")
        case .live: Phrase("Live conversation", "Conversación en vivo")
        case .models: Phrase("Local models", "Modelos locales")
        case .usage: Phrase("Usage and metrics", "Uso y métricas")
        case .about: Phrase("About", "Acerca de")
        }
    }

    var hint: Phrase {
        switch self {
        case .general:
            Phrase("How you talk to me and what you let me do on this Mac.",
                   "Cómo me hablás y qué me dejás hacer en esta Mac.")
        case .profile:
            Phrase("To fill in forms for you without sending them to any model.",
                   "Para completar formularios por vos sin mandarlos a ningún modelo.")
        case .notes:
            Phrase("Standing instructions I follow only inside that app. They never change what I ask you to confirm.",
                   "Instrucciones fijas que sigo solo dentro de esa app. Nunca cambian lo que pido confirmar.")
        case .routines:
            Phrase("Tasks I already did once and repeat without thinking: I keep no coordinates and nothing you typed.",
                   "Tareas que ya hice una vez y repito sin pensar: no guardo coordenadas ni lo que escribiste.")
        case .learned:
            Phrase("What I worked out by doing it, so I do it faster and a small model can do it too.",
                   "Lo que aprendí haciéndolo, para hacerlo más rápido y que un modelo chico también pueda.")
        case .behavior:
            Phrase("What I do with what you ask, and how much of it you watch.",
                   "Qué hago con lo que me pedís, y cuánto me ves hacerlo.")
        case .screen:
            Phrase("What the model sees of your window, and who reviews what I did.",
                   "Qué ve el modelo de tu ventana, y quién revisa lo que hice.")
        case .privacy:
            Phrase("What leaves this Mac with the current settings, and what never does.",
                   "Qué sale de esta Mac con los ajustes de ahora, y qué no sale nunca.")
        case .account:
            Phrase("I handle the simple things on this Mac. For a task of several steps I use the model you choose here.",
                   "Lo simple lo resuelvo en esta Mac. Para una tarea de varios pasos uso el modelo que elijas acá.")
        case .providers:
            Phrase("Give me a model. Use the subscription you already have, a key, or one that runs here.",
                   "Dame un modelo. Usá la suscripción que ya tenés, una clave, o uno que corra acá.")
        case .live:
            Phrase("A model that listens, watches and speaks at once, and acts while you keep talking.",
                   "Un modelo que escucha, mira y habla a la vez, y actúa mientras seguís hablando.")
        case .models:
            Phrase("What runs on this Mac. Each is downloaded once and verified before use.",
                   "Lo que corre en esta Mac. Se bajan una vez y se verifican antes de usarse.")
        case .usage:
            Phrase("How much I solve here and how much in the cloud. I count only times and results, never what you said.",
                   "Cuánto resuelvo acá y cuánto en la nube. Solo cuento tiempos y resultados, nunca lo que dijiste.")
        case .about:
            Phrase("Drive your Mac by voice: you speak, and I act while you are still speaking.",
                   "Manejá tu Mac con la voz: hablás, y actúo mientras seguís hablando.")
        }
    }

    var icon: Icon {
        switch self {
        case .general: .sliders
        case .profile: .person
        case .notes: .note
        case .routines: .routine
        case .learned: .book
        case .behavior: .cursor
        case .screen: .display
        case .privacy: .shield
        case .account: .sparkles
        case .providers: .plug
        case .live: .waveform
        case .models: .box
        case .usage: .chart
        case .about: .about
        }
    }
}
