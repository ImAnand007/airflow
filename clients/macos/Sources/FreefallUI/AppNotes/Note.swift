import Foundation

/// One standing instruction the planner follows in an app, as the core's notes file keeps it.
public struct AppNote: Codable, Equatable, Sendable {
    /// Bundle identity of the app, empty when the note names it by name only.
    public let bundleID: String
    /// App name shown to the person.
    public let appName: String
    /// The instruction itself.
    public let text: String

    /// Names the app and the instruction.
    public init(bundleID: String, appName: String, text: String) {
        self.bundleID = bundleID
        self.appName = appName
        self.text = text
    }

    enum CodingKeys: String, CodingKey {
        case bundleID = "bundle_id", appName = "app_name", text
    }
}

/// The limits the core enforces on the notes file.
public enum NoteLimits {
    /// Apps the file may cover.
    public static let apps = 10
    /// Notes one app may hold.
    public static let notesPerApp = 5
    /// Characters one note may hold.
    public static let characters = 200
}

/// Which app a note belongs to: its bundle id when it has one, else its folded name.
public func noteGroup(_ note: AppNote) -> String {
    note.bundleID.isEmpty ? foldedNoteText(note.appName) : note.bundleID
}

/// Case- and accent-insensitive form for matching app names, like the core's `fold`.
public func foldedNoteText(_ text: String) -> String {
    text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: Locale(identifier: "en_US_POSIX"))
}
