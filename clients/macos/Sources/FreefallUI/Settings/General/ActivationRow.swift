import FreefallProtocol
import SwiftUI

/// The three ways speaking starts, and the confirmation a quiet microphone needs.
struct ActivationRow: View {
    let guide: Guide
    let last: Bool
    @Environment(\.colorScheme) private var scheme
    @State private var pending: Activation?

    var body: some View {
        let availability = ActivationAvailability(status: guide.status)

        return SettingsRow(rowTitle, hint: guide.strings.activationHint(for: availability), last: last) {
            SettingsSegmented(label: rowTitle, options: options, selection: selected, select: choose)
                .foregroundStyle(Palette(scheme).ink)
                .disabled(availability != .available)
        }
        .alert(confirmationTitle, isPresented: isConfirming) {
            Button(guide.strings.activation(.cancel), role: .cancel) { pending = nil }
                .keyboardShortcut(.defaultAction)
            if let target = pending {
                Button(guide.strings.activationConfirmationAction(for: target)) { confirm(target) }
            }
        } message: {
            Text(pending.flatMap { guide.strings.activationWarning(for: $0) } ?? "")
        }
    }

    private var rowTitle: String { guide.strings(Words.callMe) }

    private var options: [(value: Activation, title: String)] {
        Activation.allCases.map { (value: $0, title: activationTitle($0)) }
    }

    private var selected: Activation { guide.status.settings?.activation ?? .hold }

    private var confirmationTitle: String {
        pending.map { guide.strings.activationConfirmationTitle(for: $0) } ?? ""
    }

    private var isConfirming: Binding<Bool> {
        Binding(get: { pending != nil }, set: { if !$0 { pending = nil } })
    }

    private func activationTitle(_ mode: Activation) -> String {
        switch mode {
        case .hold: guide.strings.text(.hold)
        case .wake: guide.strings(Words.wake)
        case .always: guide.strings(Words.always)
        }
    }

    private func choose(_ mode: Activation) {
        perform(activationDecision(for: mode, from: selected, in: guide.status))
    }

    private func confirm(_ target: Activation) {
        pending = nil
        perform(activationDecision(for: target, from: selected, in: guide.status, isConfirmed: true))
    }

    private func perform(_ decision: ActivationDecision) {
        switch decision {
        case .confirm(let target): pending = target
        case .apply(let changes): Task { await guide.select(changes) }
        case .unavailable, .stopFirst, .unchanged: break
        }
    }
}

private enum Words {
    static let callMe = Phrase("How you call me", "Cómo me llamás")
    static let wake = Phrase("Say “Hey Freefall”", "Decir «Hola Freefall»")
    static let always = Phrase("I always listen", "Escucho siempre")
}
