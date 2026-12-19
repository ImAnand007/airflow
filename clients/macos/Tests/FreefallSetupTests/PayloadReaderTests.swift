@testable import FreefallSetup
import CryptoKit
import Foundation
import Testing

private struct Fixture {
    struct Entry {
        var id: String
        var name: String
        var data: Data
        var required = true
        var unpackTo: String?
        var bytes: Int?
        var digest: String?
        var kind = "archive"
    }

    let root: URL
    let folder: URL
    let output: URL
    var destination: URL { output.appending(path: "archive.tar.xz") }

    init() throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        folder = root.appending(path: "Payload")
        output = root.appending(path: "out")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
    }

    func writeFiles(_ entries: [Entry]) throws {
        for entry in entries {
            try entry.data.write(to: folder.appending(path: entry.name))
        }
    }

    func writeManifest(_ entries: [Entry], release: String = "1.0.0") throws {
        let items = entries.map { entry in
            let digest = entry.digest ?? payloadDigest(entry.data)
            let bytes = entry.bytes ?? entry.data.count
            let path = entry.unpackTo ?? entry.id
            let metadata = #"{"id":"\#(entry.id)","kind":"\#(entry.kind)","url":"\#(entry.name)","bytes":\#(bytes),"#
            return metadata + #""sha256":"\#(digest)","unpack_to":"\#(path)","required":\#(entry.required),"title":{"en":"Test","es":"Prueba"}}"#
        }
        let document = #"{"version":1,"release":"\#(release)","items":[\#(items.joined(separator: ","))]}"#
        try Data(document.utf8).write(to: folder.appending(path: "manifest.json"))
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }
}

private func standardEntries() -> [Fixture.Entry] {
    [Fixture.Entry(id: "runtime", name: "runtime.tar.xz", data: Data("runtime".utf8)),
     Fixture.Entry(id: "core", name: "core.tar.xz", data: Data("core".utf8)),
     Fixture.Entry(id: "models/selector", name: "selector.tar.xz", data: Data("selector".utf8)),
     Fixture.Entry(id: "models/prefilter", name: "prefilter.tar.xz", data: Data("prefilter".utf8)),
     Fixture.Entry(id: "models/stt", name: "stt.tar.xz", data: Data("stt".utf8))]
}

private func payloadDigest(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

private actor PhaseRecorder {
    private var phases: [Phase] = []
    func record(_ phase: Phase) { phases.append(phase) }
    func collected() -> [Phase] { phases }
}

private func expectIssue(_ expected: SetupIssue, performing operation: () async throws -> Void) async {
    do {
        try await operation()
        Issue.record("Expected \(expected)")
    } catch {
        #expect(error as? SetupIssue == expected)
    }
}

@Suite(.serialized) struct PayloadReaderTests {
    @Test func manifestLoadsRequiredItemsAndOptionalModel() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        for slug in ["extra", "Extra-1.v2+3"] {
            var entries = standardEntries()
            entries.append(Fixture.Entry(id: "models/\(slug)", name: "extra.tar.xz", data: Data("extra".utf8),
                                         required: false))
            try fixture.writeFiles(entries)
            try fixture.writeManifest(entries)
            let manifest = try await reader.manifest()
            #expect(manifest.release == "1.0.0" && manifest.items.count == 6)
            #expect(manifest.items.first?.url == "runtime.tar.xz")
        }
    }

    @Test func manifestRejectsSymlinkedRootAndManifest() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let entries = standardEntries()
        try fixture.writeFiles(entries)
        try fixture.writeManifest(entries)
        let manifest = fixture.folder.appending(path: "manifest.json")
        let realManifest = fixture.root.appending(path: "real-manifest.json")
        try FileManager.default.moveItem(at: manifest, to: realManifest)
        try FileManager.default.createSymbolicLink(at: manifest, withDestinationURL: realManifest)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        try FileManager.default.removeItem(at: manifest)
        try FileManager.default.moveItem(at: fixture.folder, to: fixture.root.appending(path: "Real"))
        try FileManager.default.createSymbolicLink(at: fixture.folder,
                                                   withDestinationURL: fixture.root.appending(path: "Real"))
        await expectIssue(.manifest) { _ = try await reader.manifest() }
    }

    @Test func manifestHonorsTheOneMegabyteBoundary() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        try fixture.writeManifest(standardEntries())
        let path = fixture.folder.appending(path: "manifest.json")
        let original = try Data(contentsOf: path)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let padding = Data(repeating: 0x20, count: 1024 * 1024 - original.count)
        try (original + padding).write(to: path)
        #expect(try await reader.manifest().items.count == 5)
        try (original + padding + Data(" ".utf8)).write(to: path)
        await expectIssue(.manifest) { _ = try await reader.manifest() }
    }

    @Test func manifestRejectsArchiveNamesThatAreNotFlatTarXz() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        for name in ["https://example.com/runtime.tar.xz", "runtime.zip", "runtime.tar.xz ",
                     "runtime?.tar.xz", "dir/runtime.tar.xz"] {
            var entries = standardEntries()
            entries[0].name = name
            try fixture.writeManifest(entries)
            await expectIssue(.manifest) { _ = try await reader.manifest() }
        }
    }

    @Test func manifestRejectsWrongReleaseAndInvalidMetadata() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        try fixture.writeManifest(standardEntries(), release: "2.0.0")
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        var zero = standardEntries()
        zero[0].bytes = 0
        try fixture.writeManifest(zero)
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        var duplicate = standardEntries()
        duplicate.append(Fixture.Entry(id: "models/extra", name: "RUNTIME.TAR.XZ",
                                       data: Data("extra".utf8), required: false))
        try fixture.writeManifest(duplicate)
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        var mismatch = standardEntries()
        mismatch.append(Fixture.Entry(id: "models/extra", name: "extra.tar.xz",
                                      data: Data("extra".utf8), required: false, unpackTo: "models/other"))
        try fixture.writeManifest(mismatch)
        await expectIssue(.manifest) { _ = try await reader.manifest() }
    }

    @Test func manifestRequiresCoreItemsAndOnlyModelExtras() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        var missing = standardEntries()
        missing.removeLast()
        try fixture.writeManifest(missing)
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        var optionalCore = standardEntries()
        optionalCore[2].required = false
        try fixture.writeManifest(optionalCore)
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        var requiredExtra = standardEntries()
        requiredExtra.append(Fixture.Entry(id: "models/extra", name: "extra.tar.xz",
                                           data: Data("extra".utf8), required: true))
        try fixture.writeManifest(requiredExtra)
        await expectIssue(.manifest) { _ = try await reader.manifest() }

        for slug in ["", "-extra", ".extra", "extra/inner", "extra/../inner", "extra@x"] {
            let entry = Fixture.Entry(id: "models/\(slug)", name: "inner.tar.xz", data: Data("inner".utf8), required: false)
            try fixture.writeManifest(standardEntries() + [entry])
            await expectIssue(.manifest) { _ = try await reader.manifest() }
        }
    }

    @Test func fetchCopiesTheVerifiedArchiveAndReportsProgress() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let entries = standardEntries()
        try fixture.writeFiles(entries)
        try fixture.writeManifest(entries)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let manifest = try await reader.manifest()
        let item = try #require(manifest.items.first { $0.id == "runtime" })
        let recorder = PhaseRecorder()
        try await reader.fetch(item, to: fixture.destination) { await recorder.record($0) }
        let phases = await recorder.collected()
        #expect(phases.first == .downloading(0, item.bytes))
        #expect(phases.contains(.downloading(item.bytes, item.bytes)) && phases.last == .verifying)
        #expect(try Data(contentsOf: fixture.destination) == entries[0].data)
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.output.path) == ["archive.tar.xz"])
    }

    @Test func fetchRejectsASymlinkedArchive() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let entries = standardEntries()
        try fixture.writeManifest(entries)
        let real = fixture.root.appending(path: "real.tar.xz")
        try entries[0].data.write(to: real)
        let link = fixture.folder.appending(path: "runtime.tar.xz")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: real)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let manifest = try await reader.manifest()
        let item = try #require(manifest.items.first { $0.id == "runtime" })
        await expectIssue(.storage) { try await reader.fetch(item, to: fixture.destination) { _ in } }
        #expect(!FileManager.default.fileExists(atPath: fixture.destination.path))
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.output.path).isEmpty)
    }

    @Test func fetchRejectsSizeAndHashMismatches() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let entries = standardEntries()
        try fixture.writeManifest(entries)
        try Data("runtime!".utf8).write(to: fixture.folder.appending(path: "runtime.tar.xz"))
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let manifest = try await reader.manifest()
        let item = try #require(manifest.items.first { $0.id == "runtime" })
        await expectIssue(.size) { try await reader.fetch(item, to: fixture.destination) { _ in } }

        var corrupted = entries
        corrupted[0].digest = payloadDigest(Data("wrong!!".utf8))
        try corrupted[0].data.write(to: fixture.folder.appending(path: "runtime.tar.xz"))
        try fixture.writeManifest(corrupted)
        let corruptedManifest = try await reader.manifest()
        let corruptedItem = try #require(corruptedManifest.items.first { $0.id == "runtime" })
        await expectIssue(.hash) { try await reader.fetch(corruptedItem, to: fixture.destination) { _ in } }
        #expect(!FileManager.default.fileExists(atPath: fixture.destination.path))
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.output.path).isEmpty)
    }

    @Test func fetchRefusesToOverwriteExistingOrSymlinkedDestinations() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        let entries = standardEntries()
        try fixture.writeFiles(entries)
        try fixture.writeManifest(entries)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let manifest = try await reader.manifest()
        let item = try #require(manifest.items.first { $0.id == "runtime" })
        let existing = Data("keep".utf8)
        try existing.write(to: fixture.destination)
        await expectIssue(.storage) { try await reader.fetch(item, to: fixture.destination) { _ in } }
        #expect(try Data(contentsOf: fixture.destination) == existing)

        try FileManager.default.removeItem(at: fixture.destination)
        let target = fixture.root.appending(path: "target")
        try existing.write(to: target)
        try FileManager.default.createSymbolicLink(at: fixture.destination, withDestinationURL: target)
        await expectIssue(.storage) { try await reader.fetch(item, to: fixture.destination) { _ in } }
        #expect(try Data(contentsOf: target) == existing)
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.output.path) == ["archive.tar.xz"])
    }

    @Test func fetchRemovesTheTemporaryFileWhenCancelled() async throws {
        let fixture = try Fixture()
        defer { fixture.remove() }
        var entries = standardEntries()
        entries[0].data = Data(repeating: 0x2a, count: 256 * 1024)
        try fixture.writeFiles(entries)
        try fixture.writeManifest(entries)
        let reader = PayloadReader(folder: fixture.folder, release: "1.0.0")
        let manifest = try await reader.manifest()
        let item = try #require(manifest.items.first { $0.id == "runtime" })
        do {
            try await reader.fetch(item, to: fixture.destination) { phase in
                if case .downloading(let bytes, _) = phase, bytes > 0 {
                    withUnsafeCurrentTask { $0?.cancel() }
                }
            }
            Issue.record("Expected cancellation")
        } catch {
            #expect(error is CancellationError)
        }
        #expect(!FileManager.default.fileExists(atPath: fixture.destination.path))
        #expect(try FileManager.default.contentsOfDirectory(atPath: fixture.output.path).isEmpty)
    }
}
