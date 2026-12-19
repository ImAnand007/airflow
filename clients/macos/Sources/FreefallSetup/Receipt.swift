import Darwin
import Foundation

struct Receipt: Sendable {
    let root: URL

    private static let byteLimit = 1024 * 1024
    private static let chunkSize = 64 * 1024

    func load() throws -> [String: String] {
        do {
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        } catch {
            throw SetupIssue.storage
        }

        let rootDescriptor = open(root.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard rootDescriptor >= 0 else { throw SetupIssue.storage }
        defer { _ = close(rootDescriptor) }

        guard let data = try readData(root: rootDescriptor) else { return [:] }

        do {
            return try JSONDecoder().decode([String: String].self, from: data)
        } catch is DecodingError {
            return [:]
        }
    }

    private func readData(root: Int32) throws -> Data? {
        let descriptor = openat(root, "installed.json",
                                O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        if descriptor < 0 {
            guard errno == ENOENT else { throw SetupIssue.storage }
            return nil
        }
        defer { _ = close(descriptor) }

        var info = stat()
        guard fstat(descriptor, &info) == 0, isRegular(info),
              info.st_size >= 0, info.st_size <= Int64(Self.byteLimit) else {
            throw SetupIssue.storage
        }

        return try readLimited(descriptor)
    }

    private func readLimited(_ descriptor: Int32) throws -> Data {
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: Self.chunkSize)
        while true {
            let count = buffer.withUnsafeMutableBytes { read(descriptor, $0.baseAddress, $0.count) }
            if count < 0 {
                if errno == EINTR { continue }
                throw SetupIssue.storage
            }
            guard count > 0 else { return data }
            guard count <= Self.byteLimit - data.count else { throw SetupIssue.storage }
            data.append(contentsOf: buffer[0..<count])
        }
    }

    private func isRegular(_ info: stat) -> Bool {
        (info.st_mode & S_IFMT) == S_IFREG
    }
}
