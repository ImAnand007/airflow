import Foundation

/// A note the limits refuse.
public enum NoteError: Error, Equatable {
    /// The app or the instruction was empty after cleaning.
    case missingText
    /// One app already holds its maximum of notes.
    case perAppLimit
    /// The file already covers its maximum of apps.
    case appsLimit
    /// The instruction is longer than a note may hold.
    case tooLong
}

/// The note as one plain line: newlines and runs of whitespace become single spaces.
public func noteLine(_ text: String) -> String {
    text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
}

/// The notes with `note` kept, cleaned and within the limits.
public func addingNote(_ notes: [AppNote], _ note: AppNote) throws -> [AppNote] {
    let candidate = try preparedNote(note)
    if notes.contains(candidate) { return notes }
    if countForApp(notes, candidate) >= NoteLimits.notesPerApp { throw NoteError.perAppLimit }
    if countApps(notes) >= NoteLimits.apps && !hasApp(notes, candidate) { throw NoteError.appsLimit }
    return notes + [candidate]
}

/// The notes without those of the app named by bundle id or by app name.
public func removingNotes(_ notes: [AppNote], app: String) -> [AppNote] {
    notes.filter { !namesApp($0, app: app) }
}

/// The notes cut to the limits: five per app, ten apps, and at most 200 characters each.
public func boundedNotes(_ notes: [AppNote]) -> [AppNote] {
    var kept: [AppNote] = []
    for note in notes {
        let capped = AppNote(bundleID: note.bundleID, appName: note.appName,
                             text: String(note.text.prefix(NoteLimits.characters)))
        if countForApp(kept, capped) >= NoteLimits.notesPerApp { continue }
        if countApps(kept) >= NoteLimits.apps && !hasApp(kept, capped) { continue }
        kept.append(capped)
    }
    return kept
}

private func preparedNote(_ note: AppNote) throws -> AppNote {
    if note.bundleID.trimmingCharacters(in: .whitespaces).isEmpty
        && note.appName.trimmingCharacters(in: .whitespaces).isEmpty {
        throw NoteError.missingText
    }
    let text = noteLine(note.text)
    if text.isEmpty { throw NoteError.missingText }
    if text.count > NoteLimits.characters { throw NoteError.tooLong }
    return AppNote(bundleID: note.bundleID, appName: note.appName, text: text)
}

private func namesApp(_ note: AppNote, app: String) -> Bool {
    note.bundleID == app || foldedNoteText(note.appName) == foldedNoteText(app)
}

private func countForApp(_ notes: [AppNote], _ note: AppNote) -> Int {
    notes.filter { noteGroup($0) == noteGroup(note) }.count
}

private func countApps(_ notes: [AppNote]) -> Int {
    Set(notes.map(noteGroup)).count
}

private func hasApp(_ notes: [AppNote], _ note: AppNote) -> Bool {
    notes.contains { noteGroup($0) == noteGroup(note) }
}
