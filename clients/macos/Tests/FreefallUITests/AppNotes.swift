import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private func notesDirectory() throws -> URL {
    let url = FileManager.default.temporaryDirectory.appending(path: "freefall-notes-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    return url
}

@Test func notesDecodeFromTheCoreShape() throws {
    let json = #"{"version":1,"notes":[{"bundle_id":"com.apple.Notes","app_name":"Notes","text":"Keep it short"}]}"#
    let file = try notesDirectory().appending(path: "app-notes.json")
    try Data(json.utf8).write(to: file)

    let notes = try NotesStore(file: file).read()

    #expect(notes == [AppNote(bundleID: "com.apple.Notes", appName: "Notes", text: "Keep it short")])
}

@Test func notesRoundTripThroughTheFileWithOwnerOnlyPermissions() throws {
    let base = try notesDirectory()
    let file = base.appending(path: "Freefall/app-notes.json")
    let store = NotesStore(file: file)
    let notes = [AppNote(bundleID: "", appName: "Notes", text: "Keep it short"),
                 AppNote(bundleID: "com.apple.Mail", appName: "Mail", text: "Sign as Ada")]
    try store.write(notes)

    #expect(try store.read() == notes)
    let attributes = try FileManager.default.attributesOfItem(atPath: file.path)
    #expect((attributes[.posixPermissions] as? NSNumber)?.intValue == 0o600)
    let folder = try FileManager.default.attributesOfItem(atPath: file.deletingLastPathComponent().path)
    #expect((folder[.posixPermissions] as? NSNumber)?.intValue == 0o700)

    try store.write([notes[0]])
    #expect(try store.read() == [notes[0]])
}

@Test func aNotesFileOfAnotherVersionIsIgnored() throws {
    let file = try notesDirectory().appending(path: "app-notes.json")
    try Data(#"{"version":2,"notes":[{"bundle_id":"","app_name":"Notes","text":"a"}]}"#.utf8).write(to: file)

    #expect(try NotesStore(file: file).read().isEmpty)
}

@Test func notesLimitsRefuseASixthNoteAndAnEleventhApp() throws {
    var notes: [AppNote] = []
    for index in 0..<NoteLimits.notesPerApp {
        notes = try addingNote(notes, AppNote(bundleID: "", appName: "Notes", text: "note \(index)"))
    }
    #expect(throws: NoteError.perAppLimit) {
        _ = try addingNote(notes, AppNote(bundleID: "", appName: "Notes", text: "one more"))
    }

    var apps: [AppNote] = []
    for index in 0..<NoteLimits.apps {
        apps = try addingNote(apps, AppNote(bundleID: "com.app.\(index)", appName: "App \(index)", text: "note"))
    }
    #expect(throws: NoteError.appsLimit) {
        _ = try addingNote(apps, AppNote(bundleID: "com.app.new", appName: "New", text: "note"))
    }
}

@Test func aNoteLongerThanTheLimitIsRefusedAndBoundedOnRead() throws {
    let long = String(repeating: "a", count: NoteLimits.characters + 1)

    #expect(throws: NoteError.tooLong) {
        _ = try addingNote([], AppNote(bundleID: "", appName: "Notes", text: long))
    }
    #expect(boundedNotes([AppNote(bundleID: "", appName: "Notes", text: long)]).first?.text.count
        == NoteLimits.characters)
}

@Test func notesRemoveByBundleIDOrFoldedName() {
    let notes = [AppNote(bundleID: "com.apple.Mail", appName: "Mail", text: "a"),
                 AppNote(bundleID: "", appName: "Notas", text: "b")]

    #expect(removingNotes(notes, app: "com.apple.Mail").map(\.text) == ["b"])
    #expect(removingNotes(notes, app: "notás").map(\.text) == ["a"])
}

@Test func noteTextCollapsesToASingleLine() {
    #expect(noteLine("  Keep\n\nit   short  ") == "Keep it short")
}

@Test func aNotesSymlinkIsRefused() throws {
    let base = try notesDirectory()
    let real = base.appending(path: "real.json")
    let link = base.appending(path: "app-notes.json")
    try Data(#"{"version":1,"notes":[]}"#.utf8).write(to: real)
    try FileManager.default.createSymbolicLink(at: link, withDestinationURL: real)

    #expect(throws: NotesStoreError.unsafe) { _ = try NotesStore(file: link).read() }
}

@Test @MainActor func addingANoteThroughTheGuideWritesTheFile() throws {
    let file = try notesDirectory().appending(path: "app-notes.json")
    let guide = Guide(setup: Setup(source: .development, root: file.deletingLastPathComponent()),
                      strings: Strings(language: "en"))
    guide.notesStore = NotesStore(file: file)
    guide.loadNotes()

    #expect(guide.addNote(app: "Notes", text: "  Keep it short  "))
    #expect(guide.notes == [AppNote(bundleID: "", appName: "Notes", text: "Keep it short")])
    #expect(try NotesStore(file: file).read() == guide.notes)
}
