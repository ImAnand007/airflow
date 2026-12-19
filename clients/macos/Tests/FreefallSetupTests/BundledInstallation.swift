@testable import FreefallSetup
import CryptoKit
import Foundation
import Testing

private struct ArchiveFile {
    let path: String
    let contents: String
    var isExecutable = false
}

private struct ArchivePlan {
    let id: String
    let name: String
    let files: [ArchiveFile]
}

private struct BundledFixture {
    let root: URL
    let payload: URL
    let install: URL
    let staging: URL
    let release = "1.0.0"

    init() throws {
        root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        payload = root.appending(path: "Payload")
        install = root.appending(path: "Support")
        staging = root.appending(path: "staging")
        try FileManager.default.createDirectory(at: payload, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: staging, withIntermediateDirectories: true)
    }

    func remove() {
        try? FileManager.default.removeItem(at: root)
    }
}

private func requiredLayout() -> [ArchivePlan] {
    [
        ArchivePlan(id: "runtime", name: "runtime.tar.xz",
                    files: [ArchiveFile(path: "bin/python3", contents: "synthetic interpreter\n",
                                        isExecutable: true)]),
        ArchivePlan(id: "core", name: "core.tar.xz",
                    files: [ArchiveFile(path: "runtime/server.py", contents: "synthetic server\n"),
                            ArchiveFile(path: "VERSION", contents: "1.0.0\n"),
                            ArchiveFile(path: "data/models.lock.json", contents: #"{"models":{}}"# + "\n")]),
        ArchivePlan(id: "models/selector", name: "selector.tar.xz",
                    files: [ArchiveFile(path: "config.json", contents: #"{"model":"selector"}"# + "\n"),
                            ArchiveFile(path: "model.safetensors", contents: "synthetic selector weights\n")]),
        ArchivePlan(id: "models/prefilter", name: "prefilter.tar.xz",
                    files: [ArchiveFile(path: "config.json", contents: #"{"model":"prefilter"}"# + "\n"),
                            ArchiveFile(path: "model.safetensors", contents: "synthetic prefilter weights\n")]),
        ArchivePlan(id: "models/stt", name: "stt.tar.xz",
                    files: [ArchiveFile(path: "config.json", contents: #"{"model":"stt"}"# + "\n"),
                            ArchiveFile(path: "model.safetensors", contents: "synthetic stt weights\n"),
                            ArchiveFile(path: "packed.json", contents: #"{"bits":8}"# + "\n")]),
    ]
}

private let installedPaths = [
    "runtime/bin/python3",
    "core/runtime/server.py",
    "core/VERSION",
    "core/data/models.lock.json",
    "models/selector/config.json",
    "models/selector/model.safetensors",
    "models/prefilter/config.json",
    "models/prefilter/model.safetensors",
    "models/stt/config.json",
    "models/stt/model.safetensors",
    "models/stt/packed.json",
]

private func payloadDigest(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

private func makeArchive(_ plan: ArchivePlan, in fixture: BundledFixture) throws -> Data {
    let source = fixture.staging.appending(path: plan.name)
    try FileManager.default.createDirectory(at: source, withIntermediateDirectories: true)

    for file in plan.files {
        let destination = source.appending(path: file.path)
        try FileManager.default.createDirectory(at: destination.deletingLastPathComponent(),
                                                withIntermediateDirectories: true)
        try Data(file.contents.utf8).write(to: destination)

        if file.isExecutable {
            try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: destination.path)
        }
    }

    let output = fixture.payload.appending(path: plan.name)
    try runTar(output: output, source: source, paths: plan.files.map(\.path))
    return try Data(contentsOf: output)
}

private func runTar(output: URL, source: URL, paths: [String]) throws {
    let tar = Process()
    tar.executableURL = URL(filePath: "/usr/bin/tar")
    tar.currentDirectoryURL = source
    tar.arguments = ["-cJf", output.path] + paths
    try tar.run()
    tar.waitUntilExit()
    try #require(tar.terminationStatus == 0)
}

private func manifestItem(id: String, url: String, bytes: Int, digest: String) -> String {
    """
    {"id":"\(id)","kind":"archive","url":"\(url)","bytes":\(bytes),"sha256":"\(digest)",
     "unpack_to":"\(id)","required":true,"title":{"en":"Test","es":"Prueba"}}
    """
}

private func makeRequiredPayload(in fixture: BundledFixture, corrupting corruptedID: String? = nil) throws
    -> [String: String] {
    var digests: [String: String] = [:]
    var items: [String] = []

    for plan in requiredLayout() {
        var contents = try makeArchive(plan, in: fixture)
        if plan.id == corruptedID {
            contents = Data("synthetic corrupt archive\n".utf8)
            try contents.write(to: fixture.payload.appending(path: plan.name))
        }

        let digest = payloadDigest(contents)
        digests[plan.id] = digest
        items.append(manifestItem(id: plan.id, url: plan.name, bytes: contents.count, digest: digest))
    }

    let document = """
    {"version":1,"release":"\(fixture.release)","items":[\(items.joined(separator: ","))]}
    """
    try Data(document.utf8).write(to: fixture.payload.appending(path: "manifest.json"))
    return digests
}

private func expectInstalledFile(_ path: String, in root: URL, isExecutable: Bool = false) throws {
    let url = root.appending(path: path)
    let values = try url.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey, .isExecutableKey])
    #expect(values.isRegularFile == true)
    #expect((values.fileSize ?? 0) > 0)
    if isExecutable {
        #expect(values.isExecutable == true)
    }
}

private func installedDigests(in root: URL) throws -> [String: String] {
    let receipt = root.appending(path: "installed.json")
    return try JSONDecoder().decode([String: String].self, from: Data(contentsOf: receipt))
}

private func inode(of url: URL) throws -> Int {
    let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
    let number = try #require(attributes[.systemFileNumber] as? NSNumber)
    return number.intValue
}

@Suite(.serialized) @MainActor struct BundledInstallation {
    @Test func bundledPayloadInstallsRequiredLayoutAndReusesReceiptOnRelaunch() async throws {
        let fixture = try BundledFixture()
        defer { fixture.remove() }
        let digests = try makeRequiredPayload(in: fixture)
        let source = Source.payload(fixture.payload, release: fixture.release)
        let setup = Setup(source: source, root: fixture.install)

        await setup.start()?.value

        #expect(setup.failure == nil)
        #expect(setup.requiredDone && setup.allDone)
        #expect(setup.transfers.map(\.phase) == Array(repeating: Phase.done, count: 5))
        #expect(setup.bytesDone == setup.total)

        for path in installedPaths {
            try expectInstalledFile(path, in: fixture.install, isExecutable: path == "runtime/bin/python3")
        }
        #expect(try installedDigests(in: fixture.install) == digests)
        let entries = try FileManager.default.contentsOfDirectory(atPath: fixture.install.path)
        #expect(Set(entries) == ["installed.json", "runtime", "core", "models"])

        let receipt = fixture.install.appending(path: "installed.json")
        let receiptContents = try Data(contentsOf: receipt)
        let receiptInode = try inode(of: receipt)
        let runtimeInode = try inode(of: fixture.install.appending(path: "runtime/bin/python3"))
        let relaunched = Setup(source: source, root: fixture.install)

        await relaunched.start()?.value

        #expect(relaunched.failure == nil && relaunched.allDone)
        #expect(relaunched.transfers.map(\.phase) == Array(repeating: Phase.done, count: 5))
        #expect(try Data(contentsOf: receipt) == receiptContents)
        #expect(try inode(of: receipt) == receiptInode)
        #expect(try inode(of: fixture.install.appending(path: "runtime/bin/python3")) == runtimeInode)
    }

    @Test func corruptedArchiveIsNotInstalledAfterAnEarlierValidItem() async throws {
        let fixture = try BundledFixture()
        defer { fixture.remove() }
        let digests = try makeRequiredPayload(in: fixture, corrupting: "core")
        let source = Source.payload(fixture.payload, release: fixture.release)
        let setup = Setup(source: source, root: fixture.install)

        await setup.start()?.value

        #expect(setup.failure == .unpack)
        #expect(!setup.requiredDone && !setup.allDone)
        let phases = setup.transfers.map(\.phase)
        #expect(phases == [Phase.done, .failed(.unpack), .waiting, .waiting, .waiting])
        try expectInstalledFile("runtime/bin/python3", in: fixture.install, isExecutable: true)
        #expect(!FileManager.default.fileExists(atPath: fixture.install.appending(path: "core").path))
        #expect(!FileManager.default.fileExists(atPath: fixture.install.appending(path: "models").path))
        let runtimeDigest = try #require(digests["runtime"])
        #expect(try installedDigests(in: fixture.install) == ["runtime": runtimeDigest])
    }
}
