import FreefallProtocol
import SwiftUI

/// The Behavior page: the mode, what runs while acting and whether replies are spoken.
struct BehaviorContent: View {
    let guide: Guide

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            modeSection
            if guide.mode == .act {
                SettingsNotice(strings(Text.actWarning))
            }
            actingSection
            repliesSection
        }
    }

    private enum Metrics {
        static let columnCount = 2
        static let gridGap: CGFloat = 10
    }

    private enum Text {
        static let actHint = Phrase("I act the moment you ask.", "Hago lo que pedís apenas lo decís.")
        static let guideHint = Phrase("I explain and point where to tap. I touch nothing.",
                                      "Te explico y te marco dónde tocar. No toco nada.")
        static let actWarning = Phrase(
            "In Act I send, delete, pay and type passwords without asking. Check where the request points before speaking.",
            "En Actuar envío, borro, pago y escribo contraseñas sin preguntar. "
                + "Revisá a dónde apunta el pedido antes de hablar.")
        static let whileActing = Phrase("While I work", "Mientras actúo")
        static let backgroundHint = Phrase("I work in my window while you use another. Your pointer does not move.",
                                           "Trabajo en mi ventana mientras usás otra. Tu puntero no se mueve.")
        static let showTargetsHint = Phrase("An orange border on the control, before I act.",
                                            "Un borde naranja sobre el control, antes de actuar.")
        static let browserCommandsHint = Phrase(
            "I let the planner browse when I cannot read the page address.",
            "Dejo que el planificador navegue cuando no puedo leer la dirección de la página.")
        static let replies = Phrase("Replies", "Respuestas")
        static let speakRepliesHint = Phrase("I read them out loud, with this Mac's voice. Escape twice silences me.",
                                             "Las leo en voz alta, con la voz de esta Mac. Escape dos veces me calla.")
    }

    private var strings: Strings { guide.strings }

    private var values: BehaviorValues { BehaviorValues(guide.status.settings) }

    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible()), count: Metrics.columnCount)
    }

    private var modeSection: some View {
        SettingsSection(strings.copy(.mode)) {
            LazyVGrid(columns: columns, spacing: Metrics.gridGap) {
                modeCard(.act, strings.copy(.modeAct), strings(Text.actHint))
                modeCard(.guide, strings.copy(.modeGuide), strings(Text.guideHint))
            }
        }
    }

    private func modeCard(_ option: Mode, _ title: String, _ hint: String) -> some View {
        ChoiceCard(title: title, hint: hint, selected: guide.mode == option) {
            guide.setMode(option)
        }.disabled(!values.isConnected)
    }

    private var actingSection: some View {
        SettingsSection(strings(Text.whileActing)) {
            SettingsCard {
                SettingsRow(strings.copy(.background), hint: strings(Text.backgroundHint)) {
                    flip(values.background, label: strings.copy(.background), field: \.background)
                }
                SettingsRow(strings.copy(.showTargets), hint: strings(Text.showTargetsHint)) {
                    flip(values.showTargets, label: strings.copy(.showTargets), field: \.showTargets)
                }
                SettingsRow(strings.copy(.browserCommands), hint: strings(Text.browserCommandsHint), last: true) {
                    flip(values.browserCommands, label: strings.copy(.browserCommands), field: \.browserCommands)
                }
            }
        }
    }

    private var repliesSection: some View {
        SettingsSection(strings(Text.replies)) {
            SettingsCard {
                SettingsRow(strings.copy(.speakReplies), hint: strings(Text.speakRepliesHint), last: true) {
                    flip(values.speakReplies, label: strings.copy(.speakReplies), field: \.speakReplies)
                }
            }
        }
    }

    private func flip(_ isOn: Bool, label: String, field: WritableKeyPath<Changes, Bool?>) -> some View {
        Flip(on: isOn, label: label) {
            Task { await guide.select(Changes(field, !isOn)) }
        }.disabled(!values.isConnected)
    }
}
