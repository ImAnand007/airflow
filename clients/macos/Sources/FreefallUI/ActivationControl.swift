import Foundation
import FreefallCore
import FreefallProtocol
import SwiftUI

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
    func activation(_ key: ActivationCopy) -> String {
        let pair = key.translations
        return spanish ? pair.es : pair.en
    }

    func activationHint(for availability: ActivationAvailability) -> String {
        switch availability {
        case .available: ""
        case .stopFirst: activation(.stopFirst)
        case .unavailable: text(.disconnected)
        }
    }

    func activationWarning(for mode: Activation) -> String? {
        switch mode {
        case .hold: nil
        case .wake: activation(.wakeWarning)
        case .always: activation(.alwaysWarning)
        }
    }

    func activationConfirmationTitle(for mode: Activation) -> String {
        String(format: activation(.confirmationTitle), name(mode))
    }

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

struct ActivationControl: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    @State private var pending: Activation?

    var body: some View {
        if let settings = guide.status.settings {
            content(settings)
        }
    }

    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }

    private func content(_ settings: FreefallProtocol.Settings) -> some View {
        let availability = ActivationAvailability(status: guide.status)
        let title = pending.map { strings.activationConfirmationTitle(for: $0) } ?? ""
        return VStack(alignment: .leading, spacing: 0) {
            SettingRow(title: strings.text(.activation), hint: strings.activationHint(for: availability)) {
                activationControl(settings, availability: availability)
            }
            if let warning = strings.activationWarning(for: settings.activation) {
                ActivationNotice(text: warning)
            }
        }
        .alert(title, isPresented: isConfirming) {
            Button(strings.activation(.cancel), role: .cancel) { pending = nil }
                .keyboardShortcut(.defaultAction)
            if let target = pending {
                Button(strings.activationConfirmationAction(for: target)) { confirm(target) }
            }
        } message: {
            Text(pending.flatMap { strings.activationWarning(for: $0) } ?? "")
        }
    }

    private var isConfirming: Binding<Bool> {
        Binding(get: { pending != nil }, set: { if !$0 { pending = nil } })
    }

    @ViewBuilder private func activationControl(
        _ settings: FreefallProtocol.Settings,
        availability: ActivationAvailability
    ) -> some View {
        let label = strings.name(settings.activation) + " · " + strings.copy(.change)
        Group {
            if snapshot {
                Text(label).figtree(Design.TypeSize.body, .medium)
            } else {
                activationMenu(label, settings: settings, availability: availability)
            }
        }
        .padding(.horizontal, Design.Space.control)
        .frame(height: Design.compactButton)
        .background(
            palette.paper.opacity(Design.Alpha.button),
            in: RoundedRectangle(cornerRadius: Design.buttonRadius)
        )
        .overlay(
            RoundedRectangle(cornerRadius: Design.buttonRadius)
                .strokeBorder(palette.shade.opacity(Design.Alpha.border))
        )
    }

    private func activationMenu(
        _ label: String,
        settings: FreefallProtocol.Settings,
        availability: ActivationAvailability
    ) -> some View {
        Menu {
            ForEach(Activation.allCases, id: \.self) { mode in
                Button {
                    perform(activationDecision(for: mode, from: settings.activation, in: guide.status))
                } label: {
                    if mode == settings.activation {
                        Label(strings.name(mode), systemImage: "checkmark")
                    } else {
                        Text(strings.name(mode))
                    }
                }
            }
        } label: {
            Text(label).figtree(Design.TypeSize.body, .medium)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .disabled(availability != .available)
        .accessibilityLabel(strings.text(.activation))
        .accessibilityValue(strings.name(settings.activation))
        .accessibilityHint(strings.activationHint(for: availability))
    }

    private func confirm(_ target: Activation) {
        pending = nil
        guard let settings = guide.status.settings else { return }
        let decision = activationDecision(
            for: target,
            from: settings.activation,
            in: guide.status,
            isConfirmed: true
        )
        perform(decision)
    }

    private func perform(_ decision: ActivationDecision) {
        switch decision {
        case .confirm(let target):
            pending = target
        case .apply(let changes):
            Task { await guide.select(changes) }
        case .unavailable, .stopFirst, .unchanged:
            break
        }
    }
}

private struct ActivationNotice: View {
    let text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Design.Space.compact) {
            Image(systemName: "exclamationmark.triangle.fill")
                .imageScale(.small)
                .foregroundStyle(.orange)
                .accessibilityHidden(true)
            Text(text).figtree(Design.TypeSize.caption).foregroundStyle(Palette(scheme).copy)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(.vertical, Design.Space.actions)
        .overlay(alignment: .bottom) {
            Palette(scheme).shade.opacity(Design.Alpha.divider).frame(height: 1)
        }
    }
}
