import SwiftUI

struct NotesPage: View {
    let guide: Guide

    var body: some View {
        SettingsScaffold(.notes, strings: guide.strings) {
            NotesSection(guide: guide)
        }
    }
}
