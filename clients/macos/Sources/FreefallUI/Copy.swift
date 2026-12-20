extension Strings {
    package func copy(_ key: Copy) -> String {
        let pair = key.translations
        return spanish ? pair.es : pair.en
    }
}

struct PermissionAccessibility: Equatable {
    let identifier: String
    let label: String
    let value: String
}

extension Permission {
    func accessibility(in strings: Strings) -> PermissionAccessibility {
        let state = strings.text(granted ? .granted : .needed)
        let key = permissionIdentifier(kind)
        if granted {
            return PermissionAccessibility(
                identifier: "permission.\(key).state",
                label: strings.text(permissionName(kind)),
                value: state)
        }
        let action = kind == .microphone && needsSettings ? "settings" : "allow"
        return PermissionAccessibility(
            identifier: "permission.\(key).\(action)",
            label: strings.copy(permissionAction(kind, needsSettings: needsSettings)),
            value: state)
    }
}

private func permissionName(_ kind: PermissionKind) -> Strings.Label {
    switch kind {
    case .microphone: .microphone
    case .accessibility: .accessibility
    case .inputMonitoring: .inputMonitoring
    }
}

private func permissionIdentifier(_ kind: PermissionKind) -> String {
    switch kind {
    case .microphone: "microphone"
    case .accessibility: "accessibility"
    case .inputMonitoring: "inputMonitoring"
    }
}

private func permissionAction(_ kind: PermissionKind, needsSettings: Bool) -> Copy {
    switch kind {
    case .microphone: needsSettings ? .openSettingsForMicrophone : .allowMicrophone
    case .accessibility: .allowAccessibility
    case .inputMonitoring: .allowInputMonitoring
    }
}

package enum Copy: Hashable {
    case permissions, talk, watch, asks, stop, ready, title0, title1, title2, title3, title4
    case intro0, intro1, intro2, intro3, intro4, intro5, skip, microphone, access, openSettings
    case monitorPurpose, recordingPurpose
    case microphoneSettingsHint
    case allowMicrophone, allowAccessibility, allowInputMonitoring, openSettingsForMicrophone
    case hold, release, again, holdSay, repeatSite, twice, always, hint, hello, heard, say, wiki, opened
    case blank, encyclopedia, recipient, send, sent, sorting, count, stopped, lives
    case sendMail, sendMailDetail, trySend, skipped
    case paused, downloading, fetching, verified, last, repeatOrder, stopHint, tour, closeHint, general, planner, privacy, profile, models, usage, about
    case generalHint, plannerHint, privacyHint, profileHint, modelsHint, change, holdHint
    case wakePhraseHint, alwaysListeningHint, claude, chatGPT, key, local
    case accountHint, keyHint, localHint, cloudHint, banks, government, mail, messages, passwords, terminal
    case name, email, username, phone, current, updates, version, aboutHint, fileError, finished, download
    case launchAtLogin, background, showTargets, look, backgroundHint, showTargetsHint, lookHint
    case browserCommands, browserCommandsHint
    case mode, modeAct, modeGuide, modeActHint, modeGuideHint
    case speakReplies, speakRepliesHint, lookAlways, lookAlwaysHint
    case addPrivate, privateApp, privateSite, add, remove, privateHint, privatePlaceholder
    case history, historyHint, clearHistory, clearingHistory, clearHistoryFailed, cleared(Int), nothingCleared
    case privatePage, staleAction, continuesIn(String)
    case stepOf(Int, Int), lookedAt(String)
    case liveConversation, stopConversation, dismiss, openScreenRecording
    case notes, notesHint, notesEmpty, noteAppPlaceholder, noteTextPlaceholder, addNote, removeNote
    case notesAppsLimit, notesPerAppLimit, noteTooLong, notesError

    static var allCases: [Copy] {
        [.permissions, .talk, .watch, .asks, .stop, .ready, .title0, .title1, .title2, .title3, .title4,
         .intro0, .intro1, .intro2, .intro3, .intro4, .intro5, .skip, .microphone, .access, .openSettings,
         .monitorPurpose, .recordingPurpose,
         .microphoneSettingsHint,
         .allowMicrophone, .allowAccessibility, .allowInputMonitoring, .openSettingsForMicrophone,
         .hold, .release, .again, .holdSay, .repeatSite, .twice, .always, .hint, .hello, .heard, .say, .wiki, .opened,
         .blank, .encyclopedia, .recipient, .send, .sent, .sorting, .count,
         .sendMail, .sendMailDetail, .trySend, .skipped,
         .stopped, .lives, .paused, .downloading, .fetching, .verified, .last, .repeatOrder, .stopHint, .tour, .closeHint, .general,
         .planner, .privacy, .profile, .models, .usage, .about, .generalHint, .plannerHint, .privacyHint, .profileHint,
         .modelsHint, .change, .holdHint, .wakePhraseHint, .alwaysListeningHint, .claude, .chatGPT, .key, .local,
         .accountHint, .keyHint, .localHint,
         .cloudHint, .banks, .government, .mail, .messages, .passwords, .terminal, .name, .email, .username,
         .phone, .current, .updates, .version, .aboutHint, .fileError, .finished, .download,
         .launchAtLogin, .background, .showTargets, .look, .backgroundHint, .showTargetsHint, .lookHint,
         .browserCommands, .browserCommandsHint,
         .mode, .modeAct, .modeGuide, .modeActHint, .modeGuideHint,
         .speakReplies, .speakRepliesHint, .lookAlways, .lookAlwaysHint,
         .addPrivate, .privateApp, .privateSite, .add, .remove, .privateHint, .privatePlaceholder,
         .history, .historyHint, .clearHistory, .clearingHistory, .clearHistoryFailed, .cleared(0),
         .nothingCleared, .privatePage, .staleAction, .continuesIn(""),
         .stepOf(1, 2), .lookedAt("Figma"), .lookedAt(""),
         .liveConversation, .stopConversation, .dismiss, .openScreenRecording,
         .notes, .notesHint, .notesEmpty, .noteAppPlaceholder, .noteTextPlaceholder, .addNote, .removeNote,
         .notesAppsLimit, .notesPerAppLimit, .noteTooLong, .notesError]
    }

    var translations: (en: String, es: String) {
        switch self {
        case .permissions: ("Permissions", "Permisos")
        case .talk: ("Speak", "Hablá")
        case .watch: ("Watch it work", "Mirá cómo actúa")
        case .asks: ("Direct actions", "Acciones directas")
        case .stop: ("Stop", "Frená")
        case .ready: ("Ready", "Listo")
        case .title0: ("Permissions to get started", "Permisos para empezar")
        case .title1: ("Hold and speak", "Mantené y hablá")
        case .title2: ("I act while you speak", "Actúo mientras hablás")
        case .title3: ("Actions run immediately", "Las acciones se ejecutan al instante")
        case .title4: ("Escape twice stops everything", "Escape dos veces frena todo")
        case .intro0: ("I hear you through the microphone, I watch the keyboard shortcuts and I use Accessibility to touch controls. Your voice stays on this Mac.",
                       "Te escucho por el micrófono, detecto los atajos de teclado y uso Accesibilidad para tocar controles. Tu voz se queda en esta Mac.")
        case .intro1: ("Hold the right Option key, say what you want and let go. Try it here: hold the key on the left.",
                       "Apretá la tecla Option de la derecha, decí lo que querés y soltá. Probalo acá: mantené apretada la tecla de la izquierda.")
        case .intro2: ("I open, search, type and click for you. Hold the key and say “open Wikipedia”: watch the window.",
                       "Abro, busco, escribo y hago clic por vos. Mantené la tecla y decí «abrí Wikipedia»: mirá la ventana.")
        case .intro3: ("I send, delete, pay and type passwords without asking first. Check the destination before speaking. Try it: it is an example.",
                       "Envío, borro, pago y escribo contraseñas sin pedir confirmación. Revisá el destino antes de hablar. Probalo: es un ejemplo.")
        case .intro4: ("Any time, no exceptions. Try pressing esc twice in a row.",
                       "En cualquier momento, sin excepción. Probalo: apretá dos veces seguidas la tecla esc.")
        case .intro5: ("Hold right Option and ask me anything. For complex tasks, connect an account or keep everything on this Mac. You can change it whenever you want in Settings.",
                       "Mantené Option derecha y pedime algo. Para tareas complejas, conectá una cuenta o seguí solo en esta Mac. Lo cambiás cuando quieras en Ajustes.")
        case .skip: ("Skip", "Saltear")
        case .microphone: ("To hear your voice commands.", "Para escuchar tus órdenes de voz.")
        case .monitorPurpose: ("For the talk key and the double Escape.", "Para la tecla de hablar y el doble Escape.")
        case .recordingPurpose: ("To see the window. You can allow it later.", "Para ver la ventana. Podés darlo después.")
        case .access: ("To read your window and click for you.", "Para leer tu ventana y apretar por vos.")
        case .openSettings: ("Open Settings", "Abrir Ajustes")
        case .microphoneSettingsHint:
            ("Turn on Microphone in System Settings > Privacy & Security.",
             "Activá Micrófono en Ajustes del Sistema > Privacidad y seguridad.")
        case .allowMicrophone: ("Allow Microphone", "Permitir Micrófono")
        case .allowAccessibility: ("Allow Accessibility", "Permitir Accesibilidad")
        case .allowInputMonitoring: ("Allow Input Monitoring", "Permitir Monitorización de entrada")
        case .openSettingsForMicrophone: ("Open Settings for Microphone", "Abrir Ajustes para Micrófono")
        case .hold: ("Press and hold", "Mantené apretado")
        case .release: ("Let go when you finish", "Soltá cuando termines")
        case .again: ("Good. Try it again.", "Bien. Podés repetirlo.")
        case .holdSay: ("Hold and say it", "Mantené apretado y decilo")
        case .repeatSite: ("Good. Try any app or site.", "Bien. Así con cualquier app o sitio.")
        case .twice: ("Twice in a row", "Dos veces seguidas")
        case .always: ("Good. It always works.", "Bien. Funciona siempre.")
        case .hint: ("Hold ⌥ to speak", "Mantené ⌥ para hablar")
        case .hello: ("hello, can you hear me?", "hola, ¿me escuchás bien?")
        case .heard: ("That’s it: hold, speak, release.", "Eso es todo: mantené, hablá, soltá.")
        case .say: ("Say: “open Wikipedia”", "Decí: «abrí Wikipedia»")
        case .wiki: ("open Wikipedia", "abrí Wikipedia")
        case .opened: ("Opened Wikipedia in your browser.", "Abrí Wikipedia en tu navegador.")
        case .blank: ("New tab", "Nueva pestaña")
        case .encyclopedia: ("The free encyclopedia", "La enciclopedia libre")
        case .recipient: ("To: team@example.com", "Para: equipo@ejemplo.com")
        case .send: ("Send", "Enviar")
        case .sent: ("Example only. Nothing was sent.", "Es un ejemplo. No se envió nada.")
        case .sendMail: ("“Send this email”", "«Enviá este correo»")
        case .sendMailDetail: ("The “Send” button in this email", "Botón «Enviar» de este correo")
        case .trySend: ("Try sending", "Probar el envío")
        case .skipped: ("Nothing sent.", "No envié nada.")
        case .sorting: ("Organizing Downloads", "Ordenando la carpeta Descargas")
        case .count: ("2 of 5", "2 de 5")
        case .stopped: ("Stopped. I touched nothing else.", "Frenado. No toqué nada más.")
        case .lives: ("Lives in the menu bar", "Vive en la barra de menú")
        case .paused: ("Download paused", "Descarga en pausa")
        case .downloading: ("Preparing local models", "Preparando modelos locales")
        case .fetching: ("Downloading what is needed", "Bajando lo necesario")
        case .verified: ("Everything downloaded and verified", "Todo descargado y verificado")
        case .last: ("Last request", "Última orden")
        case .repeatOrder: ("Repeat", "Repetir")
        case .stopHint: ("or esc twice", "o esc dos veces")
        case .tour: ("Take the tour", "Ver el recorrido")
        case .closeHint: ("You can talk to me when this finishes. You can close this.", "Vas a poder hablarme apenas termine. Podés cerrar esto.")
        case .general: ("General", "General")
        case .planner: ("Intelligence", "Inteligencia")
        case .usage: ("Usage & metrics", "Uso y métricas")
        case .privacy: ("Privacy", "Privacidad")
        case .profile: ("Your details", "Tus datos")
        case .models: ("Models", "Modelos")
        case .about: ("About", "Acerca de")
        case .generalHint: ("How you talk to me and how I reply.", "Cómo me hablás y cómo te respondo.")
        case .plannerHint: ("Freefall works on this Mac first. Choose an account for complex requests.", "Freefall intenta resolver tus pedidos en esta Mac. Elegí una cuenta para tareas complejas.")
        case .privacyHint:
            ("Private apps, sites and request history stay on this Mac, whatever planner you choose.",
             "Las apps y los sitios privados, y el historial de órdenes, quedan en esta Mac, elijas el planificador que elijas.")
        case .profileHint: ("I fill in forms on this Mac using placeholders like {me.email}. Once entered, your details may be visible in the window.", "Completo formularios en esta Mac con marcadores como {me.email}. Una vez ingresados, tus datos pueden quedar visibles en la ventana.")
        case .modelsHint: ("Installed models are reused. Only missing or updated files are installed.",
                          "Los modelos instalados se reutilizan. Solo se instala lo que falta o cambió.")
        case .change: ("Change", "Cambiar")
        case .holdHint: ("Hold it while you speak.", "Mantenela apretada mientras hablás.")
        case .wakePhraseHint: ("Say “Hey Freefall”", "Decí «Hola Freefall»")
        case .alwaysListeningHint: ("Listening continuously", "Escucha continua")
        case .claude: ("Your Claude account", "Tu cuenta de Claude")
        case .chatGPT: ("Your ChatGPT account", "Tu cuenta de ChatGPT")
        case .key: ("An API key", "Una clave")
        case .local: ("Only on this Mac", "Solo en esta Mac")
        case .accountHint: ("Uses your plan or available credits.", "Usa tu plan o tus créditos disponibles.")
        case .keyHint: ("OpenRouter API key. Stored in Keychain.", "Clave de API de OpenRouter. Queda en el llavero.")
        case .localHint: ("Plans on this Mac. No long tasks.", "Planifica en esta Mac. Sin tareas largas.")
        case .cloudHint:
            ("If you enable cloud planning, the planner can see ordinary window text, including rows and field values. Controls mode reads no page text and sends no images. With Look on in content mode, API and gateway planners that accept images can also receive an unredacted image of the window or work area and a partial transcript while you are still speaking, before the final command; cancelling, replacing or not using the command later does not retract what was sent. Secret masking is phrase-based and cannot cover a value spoken before you identify its type. Subscriptions stay text-only.",
             "Si activás el planificador en la nube, puede ver el texto común de la ventana, incluidas las filas y los valores de los campos. El modo controles no lee texto de página ni envía imágenes. Con Mirar activado en modo contenido, los planificadores de API y gateway que aceptan imágenes también pueden recibir una imagen de la ventana o del área de trabajo sin ocultar nada y una transcripción parcial mientras hablás, antes de la orden final; cancelar, reemplazar o no usar la orden después no retira lo que ya se envió. El ocultamiento de secretos se basa en frases y no puede cubrir un valor dicho antes de identificar su tipo. Las suscripciones siguen siendo solo texto.")
        case .banks: ("Banks", "Bancos")
        case .government: ("Government", "Gobierno")
        case .mail: ("Mail", "Mail")
        case .messages: ("Messages", "Mensajes")
        case .passwords: ("Passwords", "Contraseñas")
        case .terminal: ("Terminal", "Terminal")
        case .name: ("Name", "Nombre")
        case .email: ("Email", "Correo")
        case .username: ("Username", "Usuario")
        case .phone: ("Phone", "Teléfono")
        case .current: ("Up to date", "Al día")
        case .updates: ("Check for updates", "Buscar actualizaciones")
        case .version: ("Version %@ · open source", "Versión %@ · código abierto")
        case .aboutHint:
            ("Control your Mac with your voice. Local first: audio stays on this Mac.",
             "Manejá tu Mac con la voz. Local primero: el audio se queda en esta Mac.")
        case .fileError: ("Could not read or save your details.", "No pude leer o guardar tus datos.")
        case .finished: ("Done in", "Hecho en")
        case .download: ("Download", "Bajar")
        case .launchAtLogin: ("Open at login", "Abrir al iniciar sesión")
        case .background: ("Keep going in the background", "Seguir en segundo plano")
        case .showTargets: ("Show what I am about to touch", "Mostrar lo que voy a tocar")
        case .look: ("Look at the screen when it has to", "Mirar la pantalla cuando hace falta")
        case .backgroundHint:
            ("I keep working in my window while you use another.", "Sigo en mi ventana mientras usás otra.")
        case .showTargetsHint:
            ("An orange ring over the element, before I act.", "Un borde naranja sobre el elemento, antes de actuar.")
        case .lookHint:
            ("When on in content mode with cloud planning, API and gateway planners that accept images can receive an unredacted image and a partial transcript while you are still speaking, before the final command; cancelling, replacing or not using the command later does not retract it. Secret masking is phrase-based and cannot cover a value spoken before you identify its type. Controls mode sends no image and subscriptions stay text-only.",
             "Cuando está activado en modo contenido con planificación en la nube, los planificadores de API y gateway que aceptan imágenes pueden recibir una imagen sin ocultar datos y una transcripción parcial mientras hablás, antes de la orden final; cancelar, reemplazar o no usar la orden después no retira lo enviado. El ocultamiento de secretos se basa en frases y no puede cubrir un valor dicho antes de identificar su tipo. El modo controles no envía imágenes y las suscripciones siguen siendo solo texto.")
        case .browserCommands: ("Browser commands", "Comandos del navegador")
        case .browserCommandsHint:
            ("When the browser address cannot be read, allow cloud planning to process the command. That page stays hidden from the planner, and blocked sites stay blocked.",
             "Cuando no se puede leer la dirección del navegador, permití que el planificador en la nube procese la orden. Esa página sigue oculta para el planificador y los sitios bloqueados siguen bloqueados.")
        case .mode: ("Mode", "Modo")
        case .modeAct: ("Act", "Actuar")
        case .modeGuide: ("Guide", "Guiar")
        case .modeActHint: ("I act on the request right away.", "Actúo apenas pedís algo.")
        case .modeGuideHint:
            ("I show each step and wait for your approval.", "Te muestro cada paso y espero tu aprobación.")
        case .speakReplies: ("Speak replies", "Decir las respuestas")
        case .speakRepliesHint: ("Read answers out loud.", "Lee las respuestas en voz alta.")
        case .lookAlways: ("Always show the screen to the model", "Mostrar siempre la pantalla al modelo")
        case .lookAlwaysHint:
            ("Send the screen on every request, not only when it is needed.",
             "Envía la pantalla en cada pedido, no solo cuando hace falta.")
        case .addPrivate: ("Add an app or a site", "Agregar una app o un sitio")
        case .privateApp: ("App", "App")
        case .privateSite: ("Site", "Sitio")
        case .add: ("Add", "Agregar")
        case .remove: ("Remove", "Quitar")
        case .privateHint:
            ("A bundle id or a host name. Their content stays on this Mac.",
             "Un bundle id o un nombre de host. Su contenido se queda en esta Mac.")
        case .privatePlaceholder: ("com.example.app or example.com", "com.example.app o example.com")
        case .history: ("Request history", "Historial de órdenes")
        case .historyHint:
            ("Kept on this Mac to repeat what you already did. Replay is optional.", "Se guarda en esta Mac para repetir lo que ya hiciste. Repetir es opcional.")
        case .clearHistory: ("Clear", "Borrar")
        case .clearingHistory: ("Clearing…", "Borrando…")
        case .clearHistoryFailed:
            ("Could not clear history. Try again.", "No se pudo borrar el historial. Volvé a intentar.")
        case .cleared(let entries):
            (entries == 1 ? "1 entry cleared" : "\(entries) entries cleared",
             entries == 1 ? "1 entrada borrada" : "\(entries) entradas borradas")
        case .nothingCleared: ("Nothing to clear", "No había nada para borrar")
        case .staleAction:
            ("I couldn't verify the target. Please try again.", "No pude verificar el destino. Probá de nuevo.")
        case .privatePage: ("This page is private. I only resolve it here.", "Esta página es privada. La resuelvo solo acá.")
        case .continuesIn(let app): ("Still in \(app)", "Sigue en \(app)")
        case .stepOf(let step, let total): ("\(step) of \(total)", "\(step) de \(total)")
        case .lookedAt(let app):
            app.isEmpty ? ("Looked at the screen", "Miró la pantalla") : ("Looked at \(app)", "Miró \(app)")
        case .liveConversation: ("Live conversation", "Conversación en vivo")
        case .stopConversation: ("End live conversation", "Terminar conversación en vivo")
        case .dismiss: ("Dismiss", "Descartar")
        case .openScreenRecording: ("Open Screen Recording settings", "Abrir Ajustes de Grabación de pantalla")
        case .notes: ("App notes", "Notas por app")
        case .notesHint:
            ("Standing instructions Freefall follows in one app.",
             "Instrucciones fijas que Freefall sigue en una app.")
        case .notesEmpty: ("No app notes yet.", "Todavía no hay notas por app.")
        case .noteAppPlaceholder: ("App name", "Nombre de la app")
        case .noteTextPlaceholder: ("What should I remember?", "¿Qué debería recordar?")
        case .addNote: ("Add note", "Agregar nota")
        case .removeNote: ("Remove note", "Quitar nota")
        case .notesAppsLimit: ("Notes can cover up to 10 apps.", "Las notas pueden cubrir hasta 10 apps.")
        case .notesPerAppLimit: ("Up to 5 notes per app.", "Hasta 5 notas por app.")
        case .noteTooLong: ("A note holds at most 200 characters.", "Una nota tiene como máximo 200 caracteres.")
        case .notesError: ("Could not read or save app notes.", "No pude leer o guardar las notas por app.")
        }
    }
}
