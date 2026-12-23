import AirflowProtocol

/// What the core reports in its own words, as the person reads it.
enum CoreFailures {
    static let unexpected = Phrase("Something failed inside Airflow. Try again.",
                                   "Algo falló dentro de Airflow. Probá de nuevo.")

    static let needsModel = Phrase("I need a model for this. Connect one in Settings > Providers.",
                                   "Para esto necesito un modelo. Conectá uno en Ajustes > Proveedores.")

    static let openProviders = Phrase("Open Providers", "Abrir Proveedores")

    /// The kinds of failure the core names without a message that call for more than another try.
    static let kinds: [String: Phrase] = [
        "ListenerStopping": Phrase("I am still stopping. Try again in a moment.",
                                   "Todavía estoy frenando. Probá de nuevo en un momento."),
        "BrainError": Phrase(
            "I could not start the model. Check Settings > Local models and Settings > Providers, then start again.",
            "No pude iniciar el modelo. Revisá Ajustes > Modelos locales y Ajustes > Proveedores, y volvé a empezar."),
        "PermissionError": Phrase(
            "Airflow is missing a permission. Check Accessibility (since macOS 27.3, "
                + "System & App Protection Override instead) and Input Monitoring in "
                + "System Settings > Privacy & Security, then start again.",
            "An Airflow le falta un permiso. Revisá Accesibilidad (desde macOS 27.3, "
                + "en su lugar, System & App Protection Override) y Monitorización de entrada en "
                + "Ajustes del Sistema > Privacidad y seguridad, y volvé a empezar."),
    ]

    /// What each core message says to the person, by how the message opens.
    static let known: [String: Phrase] = [
        "another command is already running": Phrase(
            "Another request is still running.",
            "Ya hay otro comando en curso."),
        "cannot clear history while another command is already running": Phrase(
            "The history cannot be cleared while a request is running. Try again when it ends.",
            "No se puede borrar el historial mientras hay otro comando en curso. Probá de nuevo."),
        "the key to talk could not be watched": Phrase(
            "I could not detect the key to talk. Allow Airflow in System Settings > Privacy & Security > Input "
                + "Monitoring, then start again.",
            "No pude detectar la tecla para hablar. Permití Airflow en Ajustes del Sistema > Privacidad y "
                + "seguridad > Monitorización de entrada, y volvé a empezar."),
        "the microphone could not be opened. Allow Airflow": Phrase(
            "I could not open the microphone. Allow Airflow in System Settings > Privacy & Security > "
                + "Microphone, then start again.",
            "No pude abrir el micrófono. Permití Airflow en Ajustes del Sistema > Privacidad y seguridad > "
                + "Micrófono, y volvé a empezar."),
        "the user said no": Phrase(
            "I stopped because you said no.",
            "Frené porque dijiste que no."),
        "this goal needs a planner": needsModel,
        "the browser did not accept the address in its open tab": Phrase(
            "The browser did not take the address in its open tab, so I opened another. Let Airflow control it "
                + "in System Settings > Privacy & Security > Automation.",
            "El navegador no aceptó la dirección en su pestaña abierta, así que abrí otra. Permití que Airflow "
                + "lo controle en Ajustes del Sistema > Privacidad y seguridad > Automatización."),
        "the browser did not go to the page": Phrase(
            "The browser did not go to the page.",
            "El navegador no fue a la página."),
        "the video page changed or could not be identified": Phrase(
            "The video page changed or I could not identify it.",
            "La página del video cambió o no pude identificarla."),
        "the step before the window did not happen": Phrase(
            "An earlier step did not work, so I did not go on.",
            "No se hizo un paso anterior, así que no seguí."),
        "an earlier step did not happen": Phrase(
            "An earlier step did not work, so I did not go on.",
            "No se hizo un paso anterior, así que no seguí."),
        "a step of the task did not happen": Phrase(
            "A step of the task did not work, so I did not go on.",
            "No se hizo un paso de la tarea, así que no seguí."),
        "a remembered step did not happen": Phrase(
            "A step I remembered did not work, so I did not go on.",
            "No se hizo un paso que recordaba, así que no seguí."),
        "the app the request opened is not the one in front": Phrase(
            "The app you asked for is not the one in front.",
            "La app que pediste no es la que está al frente."),
        "the app that was opened did not come to the front": Phrase(
            "The app I opened did not come to the front.",
            "La app que abrí no pasó al frente."),
        "the app in front is not answering": Phrase(
            "The app in front is not responding.",
            "La app que está al frente no responde."),
        "the window could not be brought to the front": Phrase(
            "I could not bring the window to the front.",
            "No pude traer la ventana al frente."),
        "this needs the window in front": Phrase(
            "The window has to be in front for this.",
            "Para esto la ventana tiene que estar al frente."),
        "its window was closed": Phrase(
            "The window was closed.",
            "Se cerró la ventana."),
        "the scroll was interrupted": Phrase(
            "The scroll was interrupted.",
            "Se interrumpió el desplazamiento."),
        "the screen request was interrupted": Phrase(
            "The request was interrupted.",
            "Se interrumpió el pedido."),
        "could not identify a single visible button": Phrase(
            "I could not tell which button you meant. Say its name.",
            "No pude saber qué botón es. Decime su nombre."),
        "the button could not be pressed": Phrase(
            "I could not press the button.",
            "No pude apretar el botón."),
        "the control could not be pressed": Phrase(
            "I could not press what you asked for.",
            "No pude apretar lo que pediste."),
        "element is disabled": Phrase(
            "That control is turned off.",
            "Ese control está desactivado."),
        "the words changed after part of the command had been carried out": Phrase(
            "The request changed when part of it was already done.",
            "El pedido cambió cuando ya había hecho una parte."),
        "the request was negated after part of it had been carried out": Phrase(
            "You cancelled the request when part of it was already done.",
            "Cancelaste el pedido cuando ya había hecho una parte."),
        "the reply could not be shown": Phrase(
            "I could not show the reply.",
            "No pude mostrar la respuesta."),
        "the memory could not be saved": Phrase(
            "I could not save what you asked me to remember.",
            "No pude guardar lo que me pediste recordar."),
        "what was learned could not be saved": Phrase(
            "I could not save what I learned.",
            "No pude guardar lo que aprendí."),
        "the key was not stored": Phrase(
            "The key was not saved.",
            "No se guardó la clave."),
        "the request carried an unmasked secret": Phrase(
            "The request had a password in plain sight, so I did not send it.",
            "El pedido tenía una clave a la vista, así que no lo mandé."),
        "the request reached its time limit": Phrase(
            "The request reached its time limit.",
            "El pedido llegó a su límite de tiempo."),
        "the request reached its cost limit": Phrase(
            "The request reached its spending limit. You can change it in Settings > Behavior.",
            "El pedido llegó a su límite de gasto. Podés cambiarlo en Ajustes > Comportamiento."),
        "the request reached its action limit": Phrase(
            "The request reached its limit of actions.",
            "El pedido llegó a su límite de acciones."),
        "the task stopped because it repeated actions without progress": Phrase(
            "I stopped the task because it kept repeating actions and got nowhere.",
            "Frené la tarea porque repetía acciones sin avanzar."),
        "the requested result could not be verified": Phrase(
            "I could not check that it was done.",
            "No pude comprobar que haya quedado hecho."),
        "the requested goal is not visible on this screen": Phrase(
            "What you asked for is not on this screen.",
            "Lo que pediste no se ve en esta pantalla."),
        "nothing was done": Phrase(
            "I did nothing: the model took the request for finished before acting.",
            "No hice nada: el modelo dio el pedido por terminado antes de actuar."),
        "no action in": Phrase(
            "The model stopped giving actions. Try again.",
            "El modelo dejó de dar acciones."),
        "the planner gave no action": Phrase(
            "The model gave no action. Try again.",
            "El modelo no dio ninguna acción."),
    ]

    private static let endings = ["Error", "Exception", "Failure", "Unavailable"]

    /// The kind of failure when the core named one instead of saying what happened, with or without its detail.
    static func kind(of message: String) -> String? {
        guard message.first?.isUppercase == true else { return nil }

        let name = String(message.prefix { $0.isLetter || $0.isNumber || $0 == "_" })
        let detail = message.dropFirst(name.count)
        if detail.isEmpty { return name }

        return detail.hasPrefix(":") && endings.contains { name.hasSuffix($0) } ? name : nil
    }
}

extension Strings {
    var openProviders: String { self(CoreFailures.openProviders) }

    /// A core failure in the interface language, with the way out the core gives a reason for.
    func coreMessage(_ failure: Failure) -> String {
        failure.needsModel ? self(CoreFailures.needsModel) : coreMessage(failure.message)
    }

    /// A core error in the interface language; one it does not know stays as the core wrote it.
    func coreMessage(_ message: String) -> String {
        if let code = LiveWarnings.code(for: message) { return self(code.phrase) }
        if let kind = CoreFailures.kind(of: message) { return self(CoreFailures.kinds[kind] ?? CoreFailures.unexpected) }

        return CoreFailures.known.first { message.hasPrefix($0.key) }.map { self($0.value) } ?? message
    }
}
