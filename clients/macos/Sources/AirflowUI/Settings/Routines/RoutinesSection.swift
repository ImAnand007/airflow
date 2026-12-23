import SwiftUI

/// Whether the core listens for "save this as" and "run", as `data/fast.yaml: routines.voice` ships it.
enum RoutineVoice {
    static let isOn = false
}

/// The saved routines and how they are used, as the Routines page shows them.
struct RoutinesSection: View {
    let guide: Guide
    var sample: RoutineSample?
    var store = RoutineStore()
    var hasVoice = RoutineVoice.isOn
    @State private var routines: [SavedRoutine] = []
    @Environment(\.colorScheme) private var scheme
    @Environment(\.snapshot) private var snapshot
    private var strings: Strings { guide.strings }
    private var palette: Palette { Palette(scheme) }
    private var listed: [SavedRoutine] { sample?.routines ?? routines }
    private var now: Date { sample?.now ?? Date() }

    var body: some View {
        VStack(alignment: .leading, spacing: SettingsDesign.pageGap) {
            if !hasVoice { note(Wording.turnedOff) }
            if !listed.isEmpty { saved } else if hasVoice { note(Wording.noneYet) }
            if hasVoice { howToUse }
        }
        .task {
            guard sample == nil, !snapshot else { return }
            routines = store.read()
        }
    }

    private var saved: some View {
        SettingsSection(strings(Wording.saved)) {
            SettingsCard {
                ForEach(Array(listed.enumerated()), id: \.element.id) { index, routine in
                    row(routine, last: index == listed.count - 1)
                }
            }
        }
    }

    private var howToUse: some View {
        SettingsSection(strings(Wording.howToUse)) {
            SettingsCard {
                SettingsRow(strings(Wording.saveTitle), hint: strings(Wording.saveHint)) { EmptyView() }
                SettingsRow(strings(Wording.repeatTitle), hint: strings(Wording.repeatHint), last: true) { EmptyView() }
            }
        }
    }

    private func note(_ wording: Phrase) -> some View {
        FlowText(strings(wording), size: Design.TypeSize.row)
            .foregroundStyle(palette.muted).frame(maxWidth: .infinity, alignment: .leading)
    }

    private func row(_ routine: SavedRoutine, last: Bool) -> some View {
        SettingsRow(strings(Wording.quoted(routine.name)), hint: detail(routine), last: last) {
            HStack(spacing: Metrics.actionGap) {
                if let day = routine.lastUsedOn { date(day) }
                Button(strings(Wording.run)) { guide.say(command(routine)) }
                    .buttonStyle(SoftButton(height: SettingsDesign.smallButtonHeight))
                    .disabled(guide.isCoreLost || !hasVoice)
                    .accessibilityLabel(strings(Wording.run) + " " + strings(Wording.quoted(routine.name)))
            }
        }
    }

    private func date(_ day: Date) -> some View {
        let formatter = RelativeDateTimeFormatter()
        formatter.locale = Locale(identifier: strings.spanish ? "es_AR" : "en_US")
        formatter.dateTimeStyle = .named
        formatter.unitsStyle = .full

        return Text(formatter.localizedString(for: day, relativeTo: now))
            .figtree(Metrics.dateSize).foregroundStyle(palette.muted)
    }

    private func detail(_ routine: SavedRoutine) -> String {
        var parts = [routine.app, routine.site].filter { !$0.isEmpty }
        parts.append(strings(Wording.steps(routine.stepCount)))

        return parts.joined(separator: Metrics.separator)
    }

    private func command(_ routine: SavedRoutine) -> String {
        strings(Wording.runCommand) + " " + routine.name
    }
}

private enum Metrics {
    static let dateSize: CGFloat = 12.5
    static let actionGap: CGFloat = 8
    static let separator = " · "
}

private enum Wording {
    static let saved = Phrase("Saved", "Guardadas")
    static let howToUse = Phrase("How to use them", "Cómo se usan")
    static let saveTitle = Phrase("Save a task", "Guardar una tarea")
    static let saveHint = Phrase("When I finish something, say “save this as…” and a name.",
                                 "Cuando termino algo, decí «guardá esto como…» y un nombre.")
    static let repeatTitle = Phrase("Run it again", "Repetirla")
    static let repeatHint = Phrase(
        "Say “run” and the name, in the same app. If something changed, I hand the rest to the planner.",
        "Decí «ejecutá» y el nombre, en la misma app. Si algo cambió, le paso el resto al planificador.")
    static let run = Phrase("Run", "Ejecutar")
    static let runCommand = Phrase("run", "ejecutá")
    static let turnedOff = Phrase(
        "Saving and running a task by its name is turned off in this version. What I learn by doing it is in Learned.",
        "Guardar y repetir una tarea por su nombre está apagado en esta versión. Lo que aprendo haciéndola está en "
            + "Aprendido.")
    static let noneYet = Phrase("I have not saved a routine yet.", "Todavía no guardé ninguna rutina.")

    static func quoted(_ name: String) -> Phrase {
        Phrase("“\(name)”", "«\(name)»")
    }

    static func steps(_ count: Int) -> Phrase {
        count == 1 ? Phrase("1 step", "1 paso") : Phrase("\(count) steps", "\(count) pasos")
    }
}
