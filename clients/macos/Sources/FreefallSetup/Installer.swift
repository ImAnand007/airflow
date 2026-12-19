import Darwin
import Foundation

struct Installer: Sendable {
    let root: URL
    var extract: @Sendable (URL, URL) throws -> Void
    private let validatesLayout: Bool
    private var files: FileManager { .default }
    private var receipt: URL { root.appending(path: "installed.json") }

    init(root: URL, extract: @escaping @Sendable (URL, URL) throws -> Void = Installer.unpack,
         validatesLayout: Bool = false) {
        self.root = root
        self.extract = extract
        self.validatesLayout = validatesLayout
    }

    func installed() throws -> [String: String] {
        try Receipt(root: root).load()
    }

    func contains(_ item: Manifest.Item, recorded: [String: String]) throws -> Bool {
        let target = try destination(item)
        var directory: ObjCBool = false
        guard recorded[item.id] == item.sha256,
              files.fileExists(atPath: target.path, isDirectory: &directory),
              directory.boolValue == (item.kind == .archive) else { return false }
        if validatesLayout && item.kind == .archive {
            return InstalledLayout.accepts(item.unpackTo, at: target)
        }
        return true
    }

    func cache(_ item: Manifest.Item) -> URL {
        root.appending(path: ".\(item.sha256)")
    }

    func remaining(_ item: Manifest.Item) throws -> Int64 {
        let part = cache(item).appendingPathExtension("part")
        guard files.fileExists(atPath: part.path) else { return item.bytes }
        let bytes = try part.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        return bytes <= item.bytes ? item.bytes - Int64(bytes) : item.bytes
    }

    func install(_ item: Manifest.Item) async throws {
        let payload = cache(item)
        do {
            try await installItem(item, payload: payload)
        } catch {
            if validatesLayout && item.kind == .archive {
                discardCachedPayload(payload)
            }
            throw error
        }
    }

    private func installItem(_ item: Manifest.Item, payload: URL) async throws {
        let target = try destination(item)
        let parent = target.deletingLastPathComponent()
        try files.createDirectory(at: parent, withIntermediateDirectories: true)
        if item.kind == .archive {
            try installArchive(payload, at: target, destination: item.unpackTo)
            guard discardCachedPayload(payload) else { throw SetupIssue.storage }
        } else {
            try publish(payload, at: target)
        }
        var recorded = try installed()
        recorded[item.id] = item.sha256
        try JSONEncoder().encode(recorded).write(to: receipt, options: .atomic)
    }

    @discardableResult
    private func discardCachedPayload(_ payload: URL) -> Bool {
        var info = stat()
        guard lstat(payload.path, &info) == 0 else { return errno == ENOENT }
        guard (info.st_mode & S_IFMT) == S_IFREG else { return true }
        return unlink(payload.path) == 0
    }

    private func discardStage(_ stage: URL) {
        var info = stat()
        guard lstat(stage.path, &info) == 0, (info.st_mode & S_IFMT) == S_IFDIR else { return }
        // Cleanup failure must not replace the installation error.
        _ = try? files.removeItem(at: stage)
    }

    private func destination(_ item: Manifest.Item) throws -> URL {
        var path = root
        for component in item.unpackTo.split(separator: "/") {
            path.append(component: String(component))
            if files.fileExists(atPath: path.path), try path.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == true {
                throw SetupIssue.storage
            }
        }
        return path
    }

    private func installArchive(_ payload: URL, at target: URL, destination: String) throws {
        let stage = target.deletingLastPathComponent().appending(path: ".\(UUID().uuidString)")
        try files.createDirectory(at: stage, withIntermediateDirectories: false)
        do {
            try extract(payload, stage)
            try Task.checkCancellation()
            if validatesLayout && !InstalledLayout.accepts(destination, at: stage) {
                throw SetupIssue.unpack
            }
            try publish(stage, at: target)
        } catch {
            discardStage(stage)
            throw error
        }
    }

    private func publish(_ stage: URL, at target: URL) throws {
        let replacing = files.fileExists(atPath: target.path)
        let flags = UInt32(replacing ? RENAME_SWAP : RENAME_EXCL)
        guard renamex_np(stage.path, target.path, flags) == 0 else { throw SetupIssue.storage }
        if replacing { try files.removeItem(at: stage) }
    }

    private static func unpack(_ archive: URL, into directory: URL) throws {
        let tar = Process()
        tar.executableURL = URL(filePath: "/usr/bin/tar")
        tar.arguments = ["-xJf", archive.path, "-C", directory.path]
        tar.standardError = FileHandle.nullDevice
        try tar.run()
        tar.waitUntilExit()
        guard tar.terminationStatus == 0 else { throw SetupIssue.unpack }
    }
}
