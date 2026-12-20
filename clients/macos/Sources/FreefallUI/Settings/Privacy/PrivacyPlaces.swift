import FreefallProtocol
import SwiftUI

/// The private places card: the strict switch and the chips of apps and sites.
struct PrivacyPlaces: View {
    let guide: Guide
    @State private var isAdding = false
    @State private var draft = ""

    var body: some View {
        let settings = guide.status.settings
        let strict = settings?.lookStrict ?? false

        return SettingsCard {
            PrivacyRow(title: guide.strings(Text.protect), hint: guide.strings(Text.protectHint)) {
                Flip(on: strict, label: guide.strings(Text.protect)) {
                    Task { await guide.select(Changes(\.lookStrict, !strict)) }
                }
            }
            ChipFlow(spacing: Metrics.chipGap) {
                ForEach(categories, id: \.self) { label in
                    PrivacyChip(title: guide.strings.copy(label))
                }
                ForEach(settings?.privateApps ?? [], id: \.self) { value in
                    PrivacyChip(title: value, removeLabel: guide.strings.copy(.remove) + " " + value) {
                        Task { await guide.removePrivate(.app, value) }
                    }
                }
                ForEach(settings?.privateSites ?? [], id: \.self) { value in
                    PrivacyChip(title: value, removeLabel: guide.strings.copy(.remove) + " " + value) {
                        Task { await guide.removePrivate(.site, value) }
                    }
                }
                AddChip(title: guide.strings.copy(.add)) { isAdding = true }
            }.padding(.vertical, Metrics.chipPadding)
        }
        .alert(guide.strings(Text.addTitle), isPresented: $isAdding) {
            TextField(guide.strings.copy(.privatePlaceholder), text: $draft)
            Button(guide.strings.copy(.add)) { add() }
            Button(guide.strings(Text.cancel), role: .cancel) {}
        } message: {
            SwiftUI.Text(guide.strings(Text.addHint))
        }
    }

    private func add() {
        let value = draft.trimmingCharacters(in: .whitespaces)
        draft = ""
        guard !value.isEmpty else { return }

        Task { await guide.addPrivate(value.contains(".") ? .site : .app, value) }
    }
}

private let categories: [Copy] = [.banks, .government, .mail, .messages, .passwords, .terminal]

private enum Metrics {
    static let chipGap: CGFloat = 7
    static let chipPadding: CGFloat = 11
}

private enum Text {
    static let protect = Phrase("Protect private apps and sites", "Proteger apps y sitios privados")
    static let protectHint = Phrase("In these places I send no text and no picture to any model: I resolve them only here.",
                                    "En estos lugares no mando texto ni imagen a ningún modelo: los resuelvo solo acá.")
    static let addTitle = Phrase("Add a private app or site", "Agregar una app o un sitio privados")
    static let addHint = Phrase("A bundle id or a host name.", "Un bundle id o un nombre de host.")
    static let cancel = Phrase("Cancel", "Cancelar")
}
