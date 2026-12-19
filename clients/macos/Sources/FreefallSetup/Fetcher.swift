import CryptoKit
import Foundation

struct Fetcher: Sendable {
    let folder: URL
    let configuration: URLSessionConfiguration
    var delay: Duration = .seconds(1)

    func manifest() async throws -> Manifest {
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        let (bytes, response) = try await session.data(from: folder.appending(path: "manifest.json"))
        guard let http = response as? HTTPURLResponse else { throw SetupIssue.network }
        guard http.statusCode == 200 else { throw SetupIssue.http(http.statusCode) }

        return try JSONDecoder().decode(Manifest.self, from: bytes)
    }

    func fetch(_ item: Manifest.Item, to destination: URL,
               progress: @Sendable (Phase) async -> Void) async throws {
        let part = destination.appendingPathExtension("part")
        let download = Download(item: item, part: part, source: item.source(beside: folder))
        let retries = 2
        for attempt in 0...retries {
            do {
                try await download.receive(configuration, progress: progress)
                try Task.checkCancellation()
                try FileManager.default.moveItem(at: part, to: destination)
                return
            } catch {
                try Task.checkCancellation()
                guard attempt < retries, transient(error) else { throw error }
                try await Task.sleep(for: delay * (attempt + 1))
            }
        }
    }

    private func transient(_ error: Error) -> Bool {
        switch error {
        case let error as URLError: error.code != .notConnectedToInternet
        case SetupIssue.http(let code): code >= 500 || code == 429
        case SetupIssue.size: true
        default: false
        }
    }
}

private struct Download {
    let item: Manifest.Item
    let part: URL
    let source: URL
    private var validator: URL { part.appendingPathExtension("validator") }
    private let files = FileManager.default

    func receive(_ configuration: URLSessionConfiguration, progress: @Sendable (Phase) async -> Void) async throws {
        if !files.fileExists(atPath: part.path) { try Data().write(to: part, options: .withoutOverwriting) }
        let output = try FileHandle(forUpdating: part)
        defer { output.closeFile() }
        var offset = Int64(try output.seekToEnd())
        if offset > item.bytes {
            try output.truncate(atOffset: 0)
            offset = 0
        }
        var hash = try hashPrefix(output)
        await progress(.downloading(offset, item.bytes))
        if offset < item.bytes {
            let stream = Stream()
            let session = URLSession(configuration: configuration, delegate: stream, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            session.dataTask(with: try request(offset)).resume()
            for try await chunk in stream.channel.stream {
                try Task.checkCancellation()
                switch chunk {
                case .headers(let response):
                    guard try restart(response, offset: offset) else { continue }
                    try output.truncate(atOffset: 0)
                    hash = SHA256()
                    offset = 0
                case .bytes(let bytes):
                    guard bytes.count <= item.bytes - offset else { throw SetupIssue.size }
                    try output.write(contentsOf: bytes)
                    hash.update(data: bytes)
                    offset += Int64(bytes.count)
                    await progress(.downloading(offset, item.bytes))
                }
            }
        }
        try Task.checkCancellation()
        guard offset == item.bytes else { throw SetupIssue.size }
        await progress(.verifying)
        try verify(hash)
    }

    private func verify(_ hash: SHA256) throws {
        if files.fileExists(atPath: validator.path) { try files.removeItem(at: validator) }
        guard hash.finalize().map({ String(format: "%02x", $0) }).joined() == item.sha256.lowercased() else {
            try files.removeItem(at: part)
            throw SetupIssue.hash
        }
    }

    private func hashPrefix(_ file: FileHandle) throws -> SHA256 {
        var hash = SHA256()
        try file.seek(toOffset: 0)
        let bufferSize = 1024 * 1024
        while let bytes = try file.read(upToCount: bufferSize) {
            try Task.checkCancellation()
            hash.update(data: bytes)
        }
        return hash
    }

    private func request(_ offset: Int64) throws -> URLRequest {
        var request = URLRequest(url: source)
        request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        guard offset > 0 else { return request }
        request.setValue("bytes=\(offset)-", forHTTPHeaderField: "Range")
        if files.fileExists(atPath: validator.path) {
            request.setValue(try String(contentsOf: validator, encoding: .utf8), forHTTPHeaderField: "If-Range")
        }
        return request
    }

    private func restart(_ response: HTTPURLResponse, offset: Int64) throws -> Bool {
        let tag = response.value(forHTTPHeaderField: "ETag") ?? response.value(forHTTPHeaderField: "Last-Modified")
        switch response.statusCode {
        case 200:
            if let tag { try tag.write(to: validator, atomically: true, encoding: .utf8) }
            else if files.fileExists(atPath: validator.path) { try files.removeItem(at: validator) }
            return true
        case 206, 416:
            let expected = "bytes \(offset)-\(item.bytes - 1)/\(item.bytes)"
            let changed = try tag.map { current in
                try files.fileExists(atPath: validator.path) && String(contentsOf: validator, encoding: .utf8) != current
            } ?? false
            guard response.statusCode == 206, !changed, response.value(forHTTPHeaderField: "Content-Range") == expected else {
                try files.removeItem(at: part)
                throw SetupIssue.size
            }
            return false
        default: throw SetupIssue.http(response.statusCode)
        }
    }
}
