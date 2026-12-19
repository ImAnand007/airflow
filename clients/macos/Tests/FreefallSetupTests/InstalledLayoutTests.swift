@testable import FreefallSetup
import Foundation
import Testing

private struct LayoutFixture {
    let root: URL
    let folder: URL

    init(folderName: String = "extracted") throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        folder = root.appending(path: folderName)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }

    func url(_ path: String) -> URL {
        path.split(separator: "/").reduce(folder) { $0.appending(path: String($1)) }
    }

    func write(_ path: String, contents: String = "content", permissions: Int = 0o644) throws {
        let target = url(path)
        try FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(contents.utf8).write(to: target)
        try FileManager.default.setAttributes([.posixPermissions: permissions], ofItemAtPath: target.path)
    }

    func makeDirectory(_ path: String) throws {
        try FileManager.default.createDirectory(at: url(path), withIntermediateDirectories: true)
    }

    func link(_ path: String, to target: String) throws {
        let link = url(path)
        try FileManager.default.createDirectory(at: link.deletingLastPathComponent(), withIntermediateDirectories: true)
        try FileManager.default.createSymbolicLink(atPath: link.path, withDestinationPath: target)
    }

    func link(_ path: String, to target: URL) throws {
        let link = url(path)
        try FileManager.default.createDirectory(at: link.deletingLastPathComponent(), withIntermediateDirectories: true)
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: target)
    }
}

@Test func coreAcceptsIsolatedArchiveContents() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("VERSION")
    try fixture.write("data/models.lock.json")
    try fixture.write("runtime/server.py")

    #expect(InstalledLayout.accepts("core", at: fixture.folder))
}

@Test func coreRejectsMissingEmptyOrDirectoryEntries() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("VERSION")
    try fixture.write("data/models.lock.json")
    try fixture.write("runtime/server.py", contents: "")
    #expect(!InstalledLayout.accepts("core", at: fixture.folder))

    try FileManager.default.removeItem(at: fixture.url("runtime/server.py"))
    try fixture.makeDirectory("runtime/server.py")
    #expect(!InstalledLayout.accepts("core", at: fixture.folder))

    try FileManager.default.removeItem(at: fixture.url("runtime/server.py"))
    try FileManager.default.removeItem(at: fixture.url("VERSION"))
    #expect(!InstalledLayout.accepts("core", at: fixture.folder))
}

@Test func coreRejectsSymbolicLinksInFilesAndDirectories() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    let other = fixture.root.appending(path: "other")
    try FileManager.default.createDirectory(at: other, withIntermediateDirectories: true)
    try Data("content".utf8).write(to: other.appending(path: "models.lock.json"))
    try fixture.write("VERSION")
    try fixture.write("runtime/server.py")
    try fixture.link("data", to: other)
    #expect(!InstalledLayout.accepts("core", at: fixture.folder))

    try FileManager.default.removeItem(at: fixture.url("data"))
    try fixture.write("data/models.lock.json")
    try fixture.write("real-version")
    try FileManager.default.removeItem(at: fixture.url("VERSION"))
    try fixture.link("VERSION", to: "real-version")
    #expect(!InstalledLayout.accepts("core", at: fixture.folder))
}

@Test func runtimeAcceptsExecutableRegularInterpreter() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("bin/python3", permissions: 0o755)

    #expect(InstalledLayout.accepts("runtime", at: fixture.folder))
}

@Test func runtimeAcceptsSafeBasenameLinkToExecutableSibling() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("bin/python3.12", permissions: 0o755)
    try fixture.link("bin/python3", to: "python3.12")

    #expect(InstalledLayout.accepts("runtime", at: fixture.folder))
}

@Test func runtimeRejectsMissingNonExecutableOrEmptyInterpreter() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    #expect(!InstalledLayout.accepts("runtime", at: fixture.folder))

    try fixture.write("bin/python3", permissions: 0o644)
    #expect(!InstalledLayout.accepts("runtime", at: fixture.folder))

    try fixture.write("bin/python3", contents: "", permissions: 0o755)
    #expect(!InstalledLayout.accepts("runtime", at: fixture.folder))
}

@Test func runtimeRejectsUnsafeOrNonRegularLinkTargets() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("outside-python", permissions: 0o755)
    try fixture.write("bin/python3.12", permissions: 0o755)
    try fixture.write("bin/python3.13", permissions: 0o644)
    try fixture.link("bin/chain", to: "python3.12")

    for target in ["../outside-python", "./python3.12", "bin/python3.12", "python3.13", "chain", "missing", ".", ".."] {
        let link = fixture.url("bin/python3")
        try? FileManager.default.removeItem(at: link)
        try FileManager.default.createSymbolicLink(atPath: link.path, withDestinationPath: target)
        #expect(!InstalledLayout.accepts("runtime", at: fixture.folder))
    }
}

@Test func runtimeRejectsSymlinkedBinDirectory() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("real/python3", permissions: 0o755)
    try fixture.link("bin", to: "real")

    #expect(!InstalledLayout.accepts("runtime", at: fixture.folder))
}

@Test func selectorAndPrefilterAcceptConfigAndWeights() throws {
    for destination in ["models/selector", "models/prefilter"] {
        let fixture = try LayoutFixture()
        defer { fixture.remove() }
        try fixture.write("config.json")
        try fixture.write("model.safetensors")
        #expect(InstalledLayout.accepts(destination, at: fixture.folder))
    }
}

@Test func modelLayoutRejectsMissingEmptyOrSymlinkedFiles() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("config.json")
    #expect(!InstalledLayout.accepts("models/selector", at: fixture.folder))

    try fixture.write("model.safetensors", contents: "")
    #expect(!InstalledLayout.accepts("models/prefilter", at: fixture.folder))

    try fixture.write("real-weights")
    try FileManager.default.removeItem(at: fixture.url("model.safetensors"))
    try fixture.link("model.safetensors", to: "real-weights")
    #expect(!InstalledLayout.accepts("models/selector", at: fixture.folder))
}

@Test func sttRequiresPackedMarker() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("config.json")
    try fixture.write("model.safetensors")
    #expect(!InstalledLayout.accepts("models/stt", at: fixture.folder))

    try fixture.write("packed.json", contents: "")
    #expect(!InstalledLayout.accepts("models/stt", at: fixture.folder))

    try fixture.write("packed.json")
    #expect(InstalledLayout.accepts("models/stt", at: fixture.folder))
}

@Test func otherModelSlugsRequireANonemptyDirectory() throws {
    let fixture = try LayoutFixture(folderName: "renamed-archive")
    defer { fixture.remove() }
    #expect(!InstalledLayout.accepts("models/extra", at: fixture.folder))

    try fixture.write("weights.bin")
    #expect(InstalledLayout.accepts("models/extra", at: fixture.folder))
    #expect(InstalledLayout.accepts("models/custom-model_1.0+test", at: fixture.folder))
}

@Test func unknownAndInvalidDestinationsFailClosed() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("config.json")
    try fixture.write("model.safetensors")
    try fixture.write("VERSION")

    for destination in ["", "core/", "CORE", "unknown", "models", "models/", "models/../selector",
                        "models/selector/child", "models/.hidden", "models/-bad", "models/extra/inner",
                        "models/extra space"] {
        #expect(!InstalledLayout.accepts(destination, at: fixture.folder))
    }
}

@Test func folderMustBeARealNonSymlinkedDirectory() throws {
    let fixture = try LayoutFixture()
    defer { fixture.remove() }
    try fixture.write("weights.bin")
    let link = fixture.root.appending(path: "link")
    try FileManager.default.createSymbolicLink(at: link, withDestinationURL: fixture.folder)
    #expect(!InstalledLayout.accepts("models/extra", at: link))

    let file = fixture.root.appending(path: "file")
    try Data("content".utf8).write(to: file)
    #expect(!InstalledLayout.accepts("models/extra", at: file))
    #expect(!InstalledLayout.accepts("models/extra", at: fixture.root.appending(path: "missing")))
}
