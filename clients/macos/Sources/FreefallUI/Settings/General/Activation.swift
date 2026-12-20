import FreefallCore
import FreefallProtocol
import Foundation

/// Copy the activation row needs beyond the shared tables.
enum ActivationCopy: CaseIterable, Hashable, Sendable {
    case cancel, confirmationTitle, confirmationAction, stopFirst, wakeWarning, alwaysWarning

    var translations: (en: String, es: String) {
        switch self {
        case .cancel: ("Cancel", "Cancelar")
        case .confirmationTitle: ("Use %@?", "¿Usar %@?")
        case .confirmationAction: ("Use %@", "Usar %@")
        case .stopFirst:
            ("Stop first to change this.", "Frená primero para cambiar esto.")
        case .wakeWarning:
            ("The microphone stays open and waits for the wake phrase.",
             "El micrófono queda abierto y espera la frase de activación.")
        case .alwaysWarning:
            ("The microphone stays on, and commands can start before you finish speaking.",
             "El micrófono queda encendido y las órdenes pueden empezar antes de que termines de hablar.")
        }
    }
}

extension Strings {
    /// One activation message in the interface language.
    func activation(_ key: ActivationCopy) -> String {
        let pair = key.translations
        return spanish ? pair.es : pair.en
    }

    /// Why the choice cannot change now, empty while it can.
    func activationHint(for availability: ActivationAvailability) -> String {
        switch availability {
        case .available: ""
        case .stopFirst: activation(.stopFirst)
        case .unavailable: text(.disconnected)
        }
    }

    /// What a microphone that stays open means, nothing for the hold key.
    func activationWarning(for mode: Activation) -> String? {
        switch mode {
        case .hold: nil
        case .wake: activation(.wakeWarning)
        case .always: activation(.alwaysWarning)
        }
    }

    /// Title of the alert that asks before a continuous microphone.
    func activationConfirmationTitle(for mode: Activation) -> String {
        String(format: activation(.confirmationTitle), name(mode))
    }

    /// Accept button of that alert.
    func activationConfirmationAction(for mode: Activation) -> String {
        String(format: activation(.confirmationAction), name(mode))
    }
}

enum ActivationAvailability: Equatable {
    case available, stopFirst, unavailable

    init(status: CoreStatus) {
        if !status.isReady || status.settings == nil {
            self = .unavailable
        } else if status.state != .stopped {
            self = .stopFirst
        } else {
            self = .available
        }
    }
}

enum ActivationDecision: Equatable {
    case unavailable
    case stopFirst
    case unchanged
    case apply(Changes)
    case confirm(Activation)
}

/// What a requested activation means for the core right now.
func activationDecision(
    for requested: Activation,
    from current: Activation,
    in status: CoreStatus,
    isConfirmed: Bool = false
) -> ActivationDecision {
    switch ActivationAvailability(status: status) {
    case .unavailable: return .unavailable
    case .stopFirst: return .stopFirst
    case .available: break
    }

    guard requested != current else { return .unchanged }

    if requested != .hold && !isConfirmed {
        return .confirm(requested)
    }

    return .apply(Changes(\.activation, requested))
}
