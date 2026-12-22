import CryptoKit
import Darwin
import Foundation

struct PayloadReader: SetupSource {
    let folder: URL
    let release: String

    private static let requiredItems: Set<String> = [
        "runtime", "core", "models/selector", "models/prefilter", "models/stt",
    ]
    private static let archiveNameCharacters: Set<Character> =
        Set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-")
    private static let sizesFilename = "sizes.json"
    private static let manifestByteLimit = 1024 * 1024
    private static let chunkSize = 64 * 1024
    private static let temporaryAttempts = 8

    init(folder: URL, release: String) {
        self.folder = folder
        self.release = release
    }

    func manifest() async throws -> Manifest {
        try Task.checkCancellation()
        let root = try openRoot(failure: .manifest)
        defer { _ = close(root) }

        let data = try readManifestData(root: root)
        let decoded: Manifest
        do {
            decoded = try JSONDecoder().decode(Manifest.self, from: data)
        } catch {
            throw SetupIssue.manifest
        }

        try validate(decoded)

        return decoded
    }

    func unpackedSizes() async throws -> [String: Int64]? {
        try Task.checkCancellation()
        let manifest = try await manifest()
        let root = try openRoot(failure: .manifest)
        defer { _ = close(root) }

        guard let data = try readSizesData(root: root) else { return nil }
        return try PayloadSizes.decode(data, for: manifest)
    }

    func fetch(_ item: Manifest.Item, to destination: URL,
               progress: @Sendable (Phase) async -> Void) async throws {
        try Task.checkCancellation()
        try validate(item)

        let result = try await writeCopy(of: item, to: destination, progress: progress)
        var isPublished = false
        defer {
            if !isPublished { _ = unlink(result.url.path) }
        }
        try Task.checkCancellation()

        await progress(.verifying)
        guard hexDigest(result.digest) == item.sha256.lowercased() else { throw SetupIssue.hash }
        try Task.checkCancellation()

        guard renamex_np(result.url.path, destination.path, UInt32(RENAME_EXCL)) == 0 else {
            throw SetupIssue.storage
        }
        isPublished = true
    }

    private func validate(_ manifest: Manifest) throws {
        guard manifest.release == release else { throw SetupIssue.manifest }

        var required = Set<String>()
        var names = Set<String>()
        for item in manifest.items {
            try validate(item)
            guard names.insert(item.url.lowercased()).inserted else { throw SetupIssue.manifest }
            if item.required { required.insert(item.unpackTo) }
        }

        guard required == Self.requiredItems else { throw SetupIssue.manifest }
    }

    private func validate(_ item: Manifest.Item) throws {
        let hasDigest = item.sha256.count == 64 && item.sha256.allSatisfy(\.isHexDigit)
        guard item.kind == .archive, item.bytes > 0, item.id == item.unpackTo,
              isArchiveName(item.url), hasDigest else { throw SetupIssue.manifest }

        if Self.requiredItems.contains(item.unpackTo) {
            guard item.required else { throw SetupIssue.manifest }
            return
        }

        guard !item.required, isModelPath(item.unpackTo) else { throw SetupIssue.manifest }
    }

    private func isArchiveName(_ name: String) -> Bool {
        let suffix = ".tar.xz"
        guard name.count > suffix.count, name.hasSuffix(suffix) else { return false }
        return name.allSatisfy(Self.archiveNameCharacters.contains)
    }

    private func isModelPath(_ path: String) -> Bool {
        let prefix = "models/"
        guard path.hasPrefix(prefix) else { return false }
        let slug = path.dropFirst(prefix.count)
        guard let first = slug.first, first.isASCII, first.isLetter || first.isNumber else { return false }
        return slug.allSatisfy(Self.archiveNameCharacters.contains)
    }

    private func openRoot(failure: SetupIssue) throws -> Int32 {
        let descriptor = open(folder.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard descriptor >= 0 else { throw failure }
        return descriptor
    }

    private func readManifestData(root: Int32) throws -> Data {
        let descriptor = openat(root, "manifest.json",
                                O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard descriptor >= 0 else { throw SetupIssue.manifest }
        defer { _ = close(descriptor) }

        var info = stat()
        guard fstat(descriptor, &info) == 0, isRegular(info),
              info.st_size >= 0, info.st_size <= Int64(Self.manifestByteLimit) else {
            throw SetupIssue.manifest
        }

        return try readLimited(descriptor, limit: Self.manifestByteLimit, failure: .manifest)
    }

    private func readSizesData(root: Int32) throws -> Data? {
        let descriptor = openat(root, Self.sizesFilename,
                                O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard descriptor >= 0 else {
            guard errno == ENOENT else { throw SetupIssue.manifest }
            return nil
        }
        defer { _ = close(descriptor) }

        var info = stat()
        guard fstat(descriptor, &info) == 0, isRegular(info),
              info.st_size >= 0, info.st_size <= Int64(PayloadSizes.byteLimit) else {
            throw SetupIssue.manifest
        }

        return try readLimited(descriptor, limit: PayloadSizes.byteLimit, failure: .manifest)
    }

    private func readLimited(_ descriptor: Int32, limit: Int, failure: SetupIssue) throws -> Data {
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: Self.chunkSize)
        while true {
            let count = buffer.withUnsafeMutableBytes { read(descriptor, $0.baseAddress, $0.count) }
            if count < 0 {
                if errno == EINTR { continue }
                throw failure
            }
            guard count > 0 else { return data }
            guard count <= limit - data.count else { throw failure }
            data.append(contentsOf: buffer[0..<count])
        }
    }

    private func writeCopy(of item: Manifest.Item, to destination: URL,
                           progress: @Sendable (Phase) async -> Void) async throws
        -> (url: URL, digest: SHA256.Digest) {
        let root = try openRoot(failure: .storage)
        defer { _ = close(root) }
        let source = try openSource(root: root, for: item)
        defer { _ = close(source) }

        let temporary = try makeTemporaryFile(beside: destination)
        var isComplete = false
        defer {
            _ = close(temporary.descriptor)
            if !isComplete { _ = unlink(temporary.url.path) }
        }

        await progress(.downloading(0, item.bytes))
        var hash = SHA256()
        var copied: Int64 = 0
        var buffer = [UInt8](repeating: 0, count: Self.chunkSize)
        while true {
            try Task.checkCancellation()
            let count = try readChunk(source, into: &buffer)
            if count == 0 { break }
            guard copied + Int64(count) <= item.bytes else { throw SetupIssue.size }
            try writeAll(temporary.descriptor, bytes: buffer, count: count)
            hash.update(data: Data(buffer[0..<count]))
            copied += Int64(count)
            await progress(.downloading(copied, item.bytes))
        }

        guard copied == item.bytes else { throw SetupIssue.size }
        isComplete = true

        return (temporary.url, hash.finalize())
    }

    private func openSource(root: Int32, for item: Manifest.Item) throws -> Int32 {
        let descriptor = openat(root, item.url, O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
        guard descriptor >= 0 else { throw SetupIssue.storage }

        var info = stat()
        guard fstat(descriptor, &info) == 0, isRegular(info) else {
            _ = close(descriptor)
            throw SetupIssue.storage
        }
        guard info.st_size == item.bytes else {
            _ = close(descriptor)
            throw SetupIssue.size
        }

        return descriptor
    }

    private func makeTemporaryFile(beside destination: URL) throws -> (descriptor: Int32, url: URL) {
        let parent = destination.deletingLastPathComponent()
        guard isDirectory(parent.path) else { throw SetupIssue.storage }
        guard isAbsent(destination.path) else { throw SetupIssue.storage }

        for _ in 0..<Self.temporaryAttempts {
            let candidate = parent.appending(path: ".\(UUID().uuidString).part")
            let descriptor = open(candidate.path,
                                  O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
            if descriptor >= 0 { return (descriptor, candidate) }
            guard errno == EEXIST else { throw SetupIssue.storage }
        }

        throw SetupIssue.storage
    }

    private func readChunk(_ descriptor: Int32, into buffer: inout [UInt8]) throws -> Int {
        while true {
            let count = buffer.withUnsafeMutableBytes { read(descriptor, $0.baseAddress, $0.count) }
            if count >= 0 { return count }
            if errno != EINTR { throw SetupIssue.storage }
        }
    }

    private func writeAll(_ descriptor: Int32, bytes: [UInt8], count: Int) throws {
        var offset = 0
        while offset < count {
            let written = bytes.withUnsafeBytes { raw -> Int in
                guard let base = raw.baseAddress else { return -1 }
                return write(descriptor, base.advanced(by: offset), count - offset)
            }
            if written < 0 {
                if errno == EINTR { continue }
                throw SetupIssue.storage
            }
            guard written > 0 else { throw SetupIssue.storage }
            offset += written
        }
    }

    private func isDirectory(_ path: String) -> Bool {
        var info = stat()
        return lstat(path, &info) == 0 && isDirectory(info)
    }

    private func isAbsent(_ path: String) -> Bool {
        var info = stat()
        return lstat(path, &info) != 0 && errno == ENOENT
    }

    private func isDirectory(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFDIR
    }

    private func isRegular(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFREG
    }

    private func hexDigest(_ digest: SHA256.Digest) -> String {
        digest.map { String(format: "%02x", $0) }.joined()
    }
}
