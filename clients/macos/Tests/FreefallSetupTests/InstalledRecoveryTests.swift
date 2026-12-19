@testable import FreefallSetup
import Foundation
import Testing

private func makeInstallationRoot() throws -> URL {
    let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
    return root
}

private func runtimeItem() throws -> Manifest.Item {
    let release = try JSONDecoder().decode(Manifest.self, from: manifest(entry("runtime", body: Data("archive".utf8))))
    return try #require(release.items.first)
}

private func installWrongLayout(_ payload: URL, _ stage: URL) throws {
    try Data("wrong".utf8).write(to: stage.appending(path: "wrong.txt"))
}

@Test func rejectsAWrongLayoutBeforePublishing() async throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let item = try runtimeItem()
    let installer = Installer(root: root, extract: installWrongLayout, validatesLayout: true)
    let payload = installer.cache(item)
    try Data("archive".utf8).write(to: payload)

    do {
        try await installer.install(item)
        Issue.record("Published an archive with a wrong layout")
    } catch {
        #expect(error as? SetupIssue == .unpack)
    }

    #expect(!FileManager.default.fileExists(atPath: payload.path))
    #expect(!FileManager.default.fileExists(atPath: root.appending(path: "runtime").path))
    #expect(try FileManager.default.contentsOfDirectory(atPath: root.path).isEmpty)
    #expect(try installer.installed().isEmpty)
}

@Test func aWrongLayoutUpdateKeepsThePreviousInstallation() async throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let runtime = root.appending(path: "runtime")
    try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: false)
    try Data("old".utf8).write(to: runtime.appending(path: "VERSION"))
    let previous = String(repeating: "a", count: 64)
    try JSONEncoder().encode(["runtime": previous]).write(to: root.appending(path: "installed.json"))
    let item = try runtimeItem()
    let installer = Installer(root: root, extract: installWrongLayout, validatesLayout: true)
    let payload = installer.cache(item)
    try Data("archive".utf8).write(to: payload)

    do {
        try await installer.install(item)
        Issue.record("Replaced an installation with a wrong layout")
    } catch {
        #expect(error as? SetupIssue == .unpack)
    }

    let recorded = try installer.installed()

    #expect(try String(contentsOf: runtime.appending(path: "VERSION"), encoding: .utf8) == "old")
    #expect(recorded["runtime"] == previous)
    #expect(!FileManager.default.fileExists(atPath: payload.path))
}

@Test func cancelledBundledInstallRemovesPayloadAndKeepsPrimaryError() async throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let runtime = root.appending(path: "runtime")
    try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: false)
    try Data("old".utf8).write(to: runtime.appending(path: "VERSION"))
    let item = try runtimeItem()
    let installer = Installer(root: root, extract: { _, stage in
        try FileManager.default.removeItem(at: stage)
    }, validatesLayout: true)
    let payload = installer.cache(item)
    try Data("archive".utf8).write(to: payload)
    let task = Task {
        withUnsafeCurrentTask { $0?.cancel() }
        try await installer.install(item)
    }

    do {
        try await task.value
        Issue.record("Installed a cancelled archive")
    } catch {
        #expect(error is CancellationError)
    }

    #expect(try String(contentsOf: runtime.appending(path: "VERSION"), encoding: .utf8) == "old")
    #expect(try installer.installed().isEmpty)
    #expect(!FileManager.default.fileExists(atPath: payload.path))
    #expect(try FileManager.default.contentsOfDirectory(atPath: root.path).sorted() == ["runtime"])
}

@Test func bundledFailureLeavesSymlinkedCacheAndUnrelatedFilesUntouched() async throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let item = try runtimeItem()
    let installer = Installer(root: root, extract: installWrongLayout, validatesLayout: true)
    let target = root.appending(path: "real-archive")
    let unrelated = root.appending(path: "unrelated")
    try Data("archive".utf8).write(to: target)
    try Data("keep".utf8).write(to: unrelated)
    try FileManager.default.createSymbolicLink(at: installer.cache(item), withDestinationURL: target)

    do {
        try await installer.install(item)
        Issue.record("Published an archive with a wrong layout")
    } catch {
        #expect(error as? SetupIssue == .unpack)
    }

    #expect(try Data(contentsOf: target) == Data("archive".utf8))
    #expect(try Data(contentsOf: unrelated) == Data("keep".utf8))
    #expect(FileManager.default.fileExists(atPath: installer.cache(item).path))
}

@Test func aReceiptClaimingCompleteWithoutRequiredFilesIsIgnored() throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let item = try runtimeItem()
    let runtime = root.appending(path: "runtime")
    try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: false)
    try JSONEncoder().encode(["runtime": item.sha256]).write(to: root.appending(path: "installed.json"))
    let installer = Installer(root: root, extract: { _, _ in }, validatesLayout: true)

    let recorded = try installer.installed()
    let accepted = try installer.contains(item, recorded: recorded)

    #expect(recorded[item.id] == item.sha256)
    #expect(!accepted)
}

@Test func layoutValidationIsDisabledByDefault() throws {
    let root = try makeInstallationRoot()
    defer { try? FileManager.default.removeItem(at: root) }
    let item = try runtimeItem()
    try FileManager.default.createDirectory(at: root.appending(path: "runtime"), withIntermediateDirectories: false)
    let installer = Installer(root: root)

    let accepted = try installer.contains(item, recorded: [item.id: item.sha256])

    #expect(accepted)
}
