import Foundation

/// A notes file the store refuses to touch.
public enum NotesStoreError: Error, Equatable {
    /// The path is a link or not a regular file this user owns.
    case unsafe
}

/// Reads and writes the core's app-notes file, in the shape `runtime/appnotes/store.py` writes.
public struct NotesStore: Sendable {
    /// Format version the core reads and writes.
    public static let version = 1
    private static let fileMode = 0o600
    private static let directoryMode = 0o700
    private let file: URL

    /// Points the store at one file.
    public init(file: URL) {
        self.file = file
    }

    /// The stored notes, bounded to the limits, or [] when the file is missing or unreadable.
    public func read() throws -> [AppNote] {
        try refuseUnsafe()
        guard let data = try? Data(contentsOf: file),
              let document = try? JSONDecoder().decode(Document.self, from: data),
              document.version == Self.version else { return [] }
        return boundedNotes(document.notes)
    }

    /// Writes the notes in one atomic, owner-only file, refusing to write through a link.
    public func write(_ notes: [AppNote]) throws {
        try refuseUnsafe()
        let document = Document(version: Self.version, notes: boundedNotes(notes))
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        var data = try encoder.encode(document)
        data.append(0x0A)
        try place(data)
    }

    private func place(_ data: Data) throws {
        let directory = file.deletingLastPathComponent()
        try FileManager.default.createDirectory(
            at: directory, withIntermediateDirectories: true,
            attributes: [.posixPermissions: Self.directoryMode])
        let temporary = directory.appending(path: ".app-notes-\(UUID().uuidString).json")
        try data.write(to: temporary, options: .atomic)
        try FileManager.default.setAttributes(
            [.posixPermissions: Self.fileMode], ofItemAtPath: temporary.path)
        _ = try FileManager.default.replaceItemAt(file, withItemAt: temporary)
    }

    private func refuseUnsafe() throws {
        let values = try? file.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey])
        guard let values else { return }
        guard values.isSymbolicLink != true, values.isRegularFile == true else {
            throw NotesStoreError.unsafe
        }
    }

    private struct Document: Codable {
        let version: Int
        let notes: [AppNote]
    }
}
