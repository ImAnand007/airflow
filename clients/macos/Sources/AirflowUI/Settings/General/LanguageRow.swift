import AirflowProtocol
import SwiftUI

/// The language the interface and the recognition prefer.
struct LanguageRow: View {
    let guide: Guide
    let settings: AirflowProtocol.Settings
    let last: Bool

    var body: some View {
        GeneralRow(guide.strings.text(.language), hint: guide.strings(Words.languageHint), last: last) {
            SettingsMenu(label: preference.title, options: options, selection: selectedIndex, select: choose)
                .disabled(guide.isCoreLost)
        }
    }

    private var preference: Preference {
        Preference.languages(guide.status.capabilities?.languages ?? ["es", "en"],
                             selected: settings.language, strings: guide.strings)
    }

    private var options: [(value: Int, title: String)] {
        preference.choices.enumerated().map { (value: $0.offset, title: $0.element.title) }
    }

    private var selectedIndex: Int {
        preference.choices.firstIndex(where: \.checked) ?? 0
    }

    private func choose(_ index: Int) {
        let changes = preference.choices[index].changes
        Task { await guide.select(changes) }
    }
}

private enum Words {
    static let languageHint = Phrase("25 languages. On automatic I detect which one you speak.",
                                     "25 idiomas. En automático detecto en cuál hablás.")
}
