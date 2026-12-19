@testable import FreefallSetup
import Foundation
import Testing

@Suite(.serialized) @MainActor struct Downloads {
    let folder = URL(string: "https://example.invalid/releases")!
    let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    let body = Data("abcdef".utf8)
    var destination: URL { root.appending(path: "payload") }
    var part: URL { destination.appendingPathExtension("part") }

    init() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
    }

    @Test func validatesManifest() throws {
        let file = entry("models/test", body: body)
        let release = try JSONDecoder().decode(Manifest.self, from: manifest(file))
        #expect(release.items.first?.unpackTo == "models/test")
        #expect(release.release == "0.2.0")
        for invalid in [manifest(file, version: 2), manifest(entry("models/../outside", body: body)), manifest(file, file)] {
            #expect(throws: SetupIssue.manifest) { try JSONDecoder().decode(Manifest.self, from: invalid) }
        }
        try FileManager.default.removeItem(at: root)
    }

    private func fetch(_ configuration: URLSessionConfiguration) async throws {
        let release = try JSONDecoder().decode(Manifest.self, from: manifest(entry("models/test", body: body)))
        let fetcher = Fetcher(folder: folder, configuration: configuration, delay: .zero)
        try await fetcher.fetch(release.items[0], to: destination) { _ in }
    }

    @Test(arguments: [true, false]) func resumesOrRestarts(honorsRange: Bool) async throws {
        try body.prefix(3).write(to: part)
        let partial = Response(status: 206, headers: ["Content-Range": "bytes 3-5/6"], body: body.suffix(3))
        try await fetch(Stub.serve(honorsRange ? partial : Response(body: body)))
        #expect(Stub.requests.first?.value(forHTTPHeaderField: "Range") == "bytes=3-")
        #expect(try Data(contentsOf: destination) == body)
        #expect(!FileManager.default.fileExists(atPath: part.path))
        try FileManager.default.removeItem(at: root)
    }

    @Test func changedValidatorDiscardsTheOldPrefix() async throws {
        try Data("old".utf8).write(to: part)
        try Data("old-tag".utf8).write(to: part.appendingPathExtension("validator"))
        let headers = ["Content-Range": "bytes 3-5/6", "ETag": "new-tag"]
        try await fetch(Stub.serve(Response(status: 206, headers: headers, body: body.suffix(3)), Response(body: body)))
        #expect(Stub.requests.first?.value(forHTTPHeaderField: "If-Range") == "old-tag")
        #expect(Stub.requests.last?.value(forHTTPHeaderField: "Range") == nil)
        #expect(try Data(contentsOf: destination) == body)
        try FileManager.default.removeItem(at: root)
    }

    @Test func rejectsCorruption() async throws {
        do {
            try await fetch(Stub.serve(Response(body: Data("wrong!".utf8))))
            Issue.record("Accepted a wrong digest")
        } catch {
            #expect(error as? SetupIssue == .hash)
        }
        #expect(!FileManager.default.fileExists(atPath: part.path))
        try FileManager.default.removeItem(at: root)
    }

    @Test func retriesTemporaryFailuresOnly() async throws {
        do {
            try await fetch(Stub.serve(Response(status: 404)))
            Issue.record("Accepted a missing file")
        } catch {
            #expect(error as? SetupIssue == .http(404))
        }
        #expect(Stub.requests.count == 1)
        try await fetch(Stub.serve(Response(status: 503), Response(body: body)))
        #expect(Stub.requests.count == 2)
        try FileManager.default.removeItem(at: root)
    }
}

@Test func aReleaseListsItsCodeAndModelsKeptElsewhere() throws {
    let digest = String(repeating: "a", count: 64)
    func item(_ id: String, kind: String, url: String, to: String, required: Bool = true) -> String {
        """
        {"id":"\(id)","kind":"\(kind)","url":"\(url)","bytes":1,"sha256":"\(digest)",
        "unpack_to":"\(to)","required":\(required),"title":{"en":"Test","es":"Prueba"}}
        """
    }
    let address = "https://github.com/owner/repo/releases/download/models-1/selector-abcdef12.tar.xz"
    let release = try JSONDecoder().decode(Manifest.self, from: manifest(
        item("runtime", kind: "archive", url: "runtime-e9d4e8716187-macos-arm64.tar.xz", to: "runtime"),
        item("core", kind: "archive", url: "core-0.2.0.tar.xz", to: "core"),
        item("models/selector", kind: "archive", url: address, to: "models/selector")))
    let folder = URL(string: "https://github.com/owner/repo/releases/download/v0.2.0")!

    #expect(release.items.map(\.unpackTo) == ["runtime", "core", "models/selector"])
    #expect(release.items[1].source(beside: folder).absoluteString == folder.absoluteString + "/core-0.2.0.tar.xz")
    #expect(release.items[2].source(beside: folder).absoluteString == address)

    for refused in ["http://github.com/owner/repo/model.tar.xz", "https://user:secret@host/model.tar.xz",
                    "https://host/model.tar.xz?token=1", "file:///etc/passwd"] {
        let bad = manifest(item("models/x", kind: "archive", url: refused, to: "models/x"))
        #expect(throws: SetupIssue.manifest) { try JSONDecoder().decode(Manifest.self, from: bad) }
    }
    let optionalCore = manifest(item("core", kind: "archive", url: "core.tar.xz", to: "core", required: false))
    #expect(throws: SetupIssue.manifest) { try JSONDecoder().decode(Manifest.self, from: optionalCore) }
}
