/// What the core reports in its own words, as the person reads it.
enum CoreFailures {
    static let unexpected = Phrase("Something failed inside Airflow. Try again.",
                                   "Algo falló dentro de Airflow. Probá de nuevo.")

    /// The kinds of failure the core names without a message that call for more than another try.
    static let kinds: [String: Phrase] = [
        "ListenerStopping": Phrase("I am still stopping. Try again in a moment.",
                                   "Todavía estoy frenando. Probá de nuevo en un momento."),
        "PermissionError": Phrase(
            "Airflow is missing a permission. Check Accessibility (System & App Protection Override since macOS "
                + "27.3) and Input Monitoring in "
                + "System Settings > Privacy & Security, then start again.",
            "An Airflow le falta un permiso. Revisá Accesibilidad (System & App Protection Override desde macOS "
                + "27.3) y Monitorización de entrada en "
                + "Ajustes del Sistema > Privacidad y seguridad, y volvé a empezar."),
    ]

    /// The Spanish of each core message, by how the message opens.
    static let spanish: [String: String] = [
        "another command is already running": "Ya hay otro comando en curso.",
        "cannot clear history while another command is already running":
            "No se puede borrar el historial mientras hay otro comando en curso. Probá de nuevo.",
        "the key to talk could not be watched":
            "No pude detectar la tecla para hablar. Permití Airflow en Ajustes del Sistema > "
            + "Privacidad y seguridad > Monitorización de entrada, y volvé a empezar.",
        "the microphone could not be opened. Allow Airflow":
            "No pude abrir el micrófono. Permití Airflow en Ajustes del Sistema > "
            + "Privacidad y seguridad > Micrófono, y volvé a empezar.",
        "the user said no": "Frené porque dijiste que no.",
        "this goal needs a planner": "Para esto necesito un modelo. Elegí una cuenta en Ajustes.",
        "the browser did not accept the address in its open tab":
            "El navegador no aceptó la dirección en su pestaña abierta, así que abrí otra. Permití que Airflow lo "
            + "controle en Ajustes del Sistema > Privacidad y seguridad > Automatización.",
        "the browser did not go to the page": "El navegador no fue a la página.",
        "the video page changed or could not be identified": "La página del video cambió o no pude identificarla.",
        "the step before the window did not happen": "No se hizo un paso anterior, así que no seguí.",
        "an earlier step did not happen": "No se hizo un paso anterior, así que no seguí.",
        "a step of the task did not happen": "No se hizo un paso de la tarea, así que no seguí.",
        "a remembered step did not happen": "No se hizo un paso que recordaba, así que no seguí.",
        "the app the request opened is not the one in front": "La app que pediste no es la que está al frente.",
        "the app that was opened did not come to the front": "La app que abrí no pasó al frente.",
        "the app in front is not answering": "La app que está al frente no responde.",
        "the window could not be brought to the front": "No pude traer la ventana al frente.",
        "this needs the window in front": "Para esto la ventana tiene que estar al frente.",
        "its window was closed": "Se cerró la ventana.",
        "the scroll was interrupted": "Se interrumpió el desplazamiento.",
        "the screen request was interrupted": "Se interrumpió el pedido.",
        "could not identify a single visible button": "No pude identificar un único botón visible.",
        "the button could not be pressed": "No pude apretar el botón.",
        "element is disabled": "Ese control está desactivado.",
        "the words changed after part of the command had been carried out":
            "El pedido cambió cuando ya había hecho una parte.",
        "the request was negated after part of it had been carried out":
            "Cancelaste el pedido cuando ya había hecho una parte.",
        "the reply could not be shown": "No pude mostrar la respuesta.",
        "the memory could not be saved": "No pude guardar lo que me pediste recordar.",
        "what was learned could not be saved": "No pude guardar lo que aprendí.",
        "the key was not stored": "No se guardó la clave.",
        "the request carried an unmasked secret": "El pedido tenía una clave a la vista, así que no lo mandé.",
        "the request reached its time limit": "El pedido llegó a su límite de tiempo.",
        "the request reached its cost limit": "El pedido llegó a su límite de gasto. Podés cambiarlo en Ajustes.",
        "the request reached its action limit": "El pedido llegó a su límite de acciones.",
        "the task stopped because it repeated actions without progress":
            "Frené la tarea porque repetía acciones sin avanzar.",
        "the requested result could not be verified": "No pude comprobar que haya quedado hecho.",
        "the requested goal is not visible on this screen": "Lo que pediste no se ve en esta pantalla.",
        "nothing was done": "No hice nada: el modelo dio el pedido por terminado antes de actuar.",
        "no action in": "El modelo dejó de dar acciones.",
        "the planner gave no action": "El modelo no dio ninguna acción.",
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
    /// A core error in the interface language; one it does not know stays as the core wrote it.
    func coreMessage(_ message: String) -> String {
        if let code = LiveWarnings.code(for: message) { return self(code.phrase) }
        if let kind = CoreFailures.kind(of: message) { return self(CoreFailures.kinds[kind] ?? CoreFailures.unexpected) }
        guard spanish else { return message }

        return CoreFailures.spanish.first { message.hasPrefix($0.key) }?.value ?? message
    }
}
