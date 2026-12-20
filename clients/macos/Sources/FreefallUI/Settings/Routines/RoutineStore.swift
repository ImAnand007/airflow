import Foundation
import FreefallCore

/// One saved routine the core can replay, without the text any step typed.
package struct SavedRoutine: Identifiable, Equatable, Sendable {
    /// The folded name it was saved under, unique in the file.
    package let name: String
    /// The app it ran in, empty when the core recorded none.
    package let app: String
    /// The site it ran in, empty when it did not run in a page.
    package let site: String
    /// How many steps a replay runs.
    package let stepCount: Int
    /// The day it was last run, or the day it was saved when it was never run.
    package let lastUsedOn: Date?

    package var id: String { name }

    package init(name: String, app: String, site: String, stepCount: Int, lastUsedOn: Date?) {
        self.name = name
        self.app = app
        self.site = site
        self.stepCount = stepCount
        self.lastUsedOn = lastUsedOn
    }
}

/// Reads the core's routines file, in the shape `runtime/routines/store.py` writes.
struct RoutineStore: Sendable {
    private static let version = 1
    private static let fileName = "routines.json"
    private let file: URL

    /// Points the reader at one file, the core's own by default.
    init(file: URL = RoutineStore.defaultFile) {
        self.file = file
    }

    /// The saved routines, or [] when the file is missing, unreadable or not ours.
    func read() -> [SavedRoutine] {
        guard isReadableFile() else { return [] }
        guard let data = try? Data(contentsOf: file),
              let document = try? JSONDecoder().decode(Document.self, from: data),
              document.version == Self.version else { return [] }

        return document.routines.compactMap(Self.saved)
    }

    private func isReadableFile() -> Bool {
        guard let values = try? file.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey]) else {
            return false
        }

        return values.isSymbolicLink != true && values.isRegularFile == true
    }

    private static func saved(_ entry: Entry) -> SavedRoutine? {
        guard let name = entry.name, !name.isEmpty, let steps = entry.steps else { return nil }

        return SavedRoutine(name: name, app: entry.app ?? "", site: entry.place ?? "", stepCount: steps.count,
                            lastUsedOn: day(entry.last ?? "") ?? day(entry.made ?? ""))
    }

    private static func day(_ text: String) -> Date? {
        let fields = text.split(separator: "-", omittingEmptySubsequences: false)
        guard fields.count == 3, let year = Int(fields[0]), let month = Int(fields[1]),
              let day = Int(fields[2]), (1...12).contains(month), (1...31).contains(day) else { return nil }

        return Calendar.current.date(from: DateComponents(year: year, month: month, day: day))
    }

    /// The core's file, or the one an earlier install left when it is the only one.
    static var defaultFile: URL {
        let files = FileManager.default
        let home = files.homeDirectoryForCurrentUser
        let variables = ProcessInfo.processInfo.environment
        let chosen = variables["FREEFALL_ROUTINES"] ?? variables["CHE_ROUTINES"]
        if let chosen, !chosen.isEmpty { return URL(filePath: (chosen as NSString).expandingTildeInPath) }

        let current = CoreLocator.support(home).appending(path: fileName)
        let earlier = home.appending(path: "Library/Application Support/che").appending(path: fileName)
        return !files.fileExists(atPath: current.path) && files.fileExists(atPath: earlier.path) ? earlier : current
    }
}

private struct Document: Decodable {
    let version: Int
    let routines: [Entry]
}

private struct Entry: Decodable {
    let name: String?
    let app: String?
    let place: String?
    let made: String?
    let last: String?
    let steps: [Step]?

    /// Counts a step without reading it: what a step typed stays in the file.
    struct Step: Decodable {
        init(from decoder: Decoder) throws {}
    }
}
