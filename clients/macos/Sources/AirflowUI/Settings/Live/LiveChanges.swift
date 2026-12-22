import SwiftUI

/// What the live conversation changes about the ordinary command loop.
struct LiveChanges: View {
    let strings: Strings

    var body: some View {
        SettingsSection(strings(Text.heading)) {
            SettingsCard {
                SettingsRow(strings(Text.listening), hint: strings(Text.listeningHint)) {
                    StatusPill(strings.text(.microphone), tone: .caution)
                }
                SettingsRow(strings(Text.screen), hint: strings(Text.screenHint)) {
                    StatusPill(strings(Text.screenPill), tone: .caution)
                }
                SettingsRow(strings(Text.interrupt), hint: strings(Text.interruptHint)) { EmptyView() }
                SettingsRow(strings(Text.longTasks), hint: strings(Text.longTasksHint), last: true) { EmptyView() }
            }
        }
    }
}

private enum Text {
    static let heading = Phrase("What changes", "Qué cambia")
    static let listening = Phrase("I listen all the time", "Te escucho todo el tiempo")
    static let listeningHint = Phrase("The microphone stays open for as long as the conversation lasts.",
                                      "El micrófono queda abierto mientras dure la conversación.")
    static let screen = Phrase("I watch the screen when it changes", "Veo la pantalla cuando cambia")
    static let screenHint = Phrase("Up to one picture per second while you speak.",
                                   "Hasta una imagen por segundo mientras hablás.")
    static let screenPill = Phrase("Screen", "Pantalla")
    static let interrupt = Phrase("Talk over me to interrupt", "Hablá encima para interrumpir")
    static let interruptHint = Phrase("I cut the voice and whatever I was doing on the spot. Escape twice works too.",
                                      "Corto la voz y lo que estaba haciendo en el acto. Escape dos veces también.")
    static let longTasks = Phrase("Long tasks", "Tareas largas")
    static let longTasksHint = Phrase("I hand them to the planner and we keep talking while it works.",
                                      "Se las paso al planificador y seguimos hablando mientras trabaja.")
}
