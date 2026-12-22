@testable import FreefallSetup
import Foundation
import Testing

extension Downloads {
    @Test func theNextRunRemovesWhatAnInterruptedInstallationLeft() async throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let earlier = String(repeating: "a", count: 64)
        let stages = [".\(UUID().uuidString)", "models/.\(UUID().uuidString)"]
        let files = [".\(UUID().uuidString).part", ".\(earlier)", ".\(earlier).part", ".\(earlier).part.validator"]
        for stage in stages {
            let weights = root.appending(path: stage).appending(path: "model.safetensors")
            try write("half", to: weights)
        }
        for file in files { try write("half", to: root.appending(path: file)) }
        let payload = Data("weights".utf8)
        let present = manifest(entry("models/main", body: payload))
        let setup = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: present), Response(body: payload)))

        await setup.start()?.value

        #expect(setup.allDone && setup.failure == nil)
        #expect(try names(in: root) == ["installed.json", "models"])
        #expect(try names(in: root.appending(path: "models")) == ["main"])
    }

    @Test func removingLeftoversKeepsTheResumableDownloadAndEverythingElse() async throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let payload = Data("abcdef".utf8)
        let release = try JSONDecoder().decode(Manifest.self, from: manifest(entry("models/main", body: payload)))
        let installer = Installer(root: root)
        let part = installer.cache(try #require(release.items.first)).appendingPathExtension("part")
        let kept = [part.lastPathComponent, part.lastPathComponent + ".validator", ".hidden", "me.yaml",
                    UUID().uuidString]
        for name in kept { try write("keep", to: root.appending(path: name)) }

        try await installer.removeLeftovers(keeping: release.items)

        #expect(try names(in: root) == kept.sorted())
    }

    private func write(_ text: String, to file: URL) throws {
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data(text.utf8).write(to: file)
    }

    private func names(in directory: URL) throws -> [String] {
        try FileManager.default.contentsOfDirectory(atPath: directory.path).sorted()
    }
}
