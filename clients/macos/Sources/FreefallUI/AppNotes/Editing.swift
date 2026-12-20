import Foundation

extension Guide {
    /// Read the notes file again.
    package func loadNotes() {
        guard let notesStore else { return }
        do {
            notes = try notesStore.read()
            notesError = false
        } catch {
            notes = []
            notesError = true
        }
    }

    /// Keep one note for an app, within the limits.
    @discardableResult
    package func addNote(app: String, text: String) -> Bool {
        guard notesStore != nil,
              let kept = try? addingNote(notes, AppNote(bundleID: "", appName: noteLine(app), text: text)) else {
            return false
        }
        notes = kept
        persistNotes()
        return true
    }

    /// Replace the words of one note, capped at what a note may hold.
    package func setNoteText(_ text: String, at index: Int) {
        guard notes.indices.contains(index) else { return }
        let note = notes[index]
        notes[index] = AppNote(bundleID: note.bundleID, appName: note.appName,
                               text: String(text.prefix(NoteLimits.characters)))
        persistNotes()
    }

    /// Drop one note.
    package func removeNote(at index: Int) {
        guard notes.indices.contains(index) else { return }
        notes.remove(at: index)
        persistNotes()
    }

    private func persistNotes() {
        guard let notesStore else { return }
        do {
            try notesStore.write(notes)
            notesError = false
        } catch {
            notesError = true
        }
    }
}
