@testable import FreefallSetup
import CryptoKit
import Foundation
import Testing

extension Downloads {
    @Test func interruptedUpdateLeavesThePreviousInstallationUsable() async throws {
        let original = Data("original".utf8)
        let present = manifest(entry("models/main", body: original))
        let first = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: present), Response(body: original)))
        await first.start()?.value
        #expect(first.allDone)

        let replacement = Data("replacement".utf8)
        let update = manifest(entry("models/main", body: replacement))
        let interrupted = Setup(source: .folder(folder), root: root,
                                configuration: Stub.serve(Response(body: update), Response(status: 0)))
        await interrupted.start()?.value
        #expect(interrupted.failure == .offline)
        #expect(try Data(contentsOf: root.appending(path: "models/main")) == original)
        #expect(try recordedDigest(for: "models/main") == digest(original))

        let stillValid = Setup(source: .folder(folder), root: root,
                               configuration: Stub.serve(Response(body: present)))
        await stillValid.start()?.value
        #expect(stillValid.allDone && Stub.requests.count == 1)
        #expect(try Data(contentsOf: root.appending(path: "models/main")) == original)
        try FileManager.default.removeItem(at: root)
    }

    @Test func corruptedUpdateLeavesThePreviousInstallationUsable() async throws {
        let original = Data("original".utf8)
        let present = manifest(entry("models/main", body: original))
        let first = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: present), Response(body: original)))
        await first.start()?.value
        #expect(first.allDone)

        let replacement = Data("replacement".utf8)
        let update = manifest(entry("models/main", body: replacement))
        let corruptedBody = Data(repeating: 0, count: replacement.count)
        let corrupted = Setup(source: .folder(folder), root: root,
                              configuration: Stub.serve(Response(body: update), Response(body: corruptedBody)))
        await corrupted.start()?.value
        #expect(corrupted.failure == .hash)
        #expect(try Data(contentsOf: root.appending(path: "models/main")) == original)
        #expect(try recordedDigest(for: "models/main") == digest(original))

        let recovered = Setup(source: .folder(folder), root: root,
                              configuration: Stub.serve(Response(body: update), Response(body: replacement)))
        await recovered.start()?.value
        #expect(recovered.allDone && recovered.failure == nil)
        #expect(try Data(contentsOf: root.appending(path: "models/main")) == replacement)
        #expect(try recordedDigest(for: "models/main") == digest(replacement))
        try FileManager.default.removeItem(at: root)
    }

    @Test func aFailedInstallHasNoTimeLeftUntilItIsRetried() async throws {
        let first = Data("first".utf8)
        let second = Data("second".utf8)
        let release = manifest(entry("models/first", body: first), entry("models/second", body: second))
        let setup = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: release),
                                                   Response(body: first, secondsBeforeBody: 0.4), Response(status: 0),
                                                   Response(body: second, secondsBeforeBody: 0.4)))
        await setup.start()?.value

        #expect(setup.failure == .offline)
        #expect(setup.bytesPerSecond > 0)
        #expect(setup.secondsLeft == nil)

        setup.retry()
        await setup.start()?.value
        #expect(setup.allDone && setup.failure == nil)
        #expect(setup.secondsLeft == 0)
        try FileManager.default.removeItem(at: root)
    }

    @Test func firstRunRemovesCorruptedDownloadAndRecoversOnRetry() async throws {
        let payload = Data("abcdef".utf8)
        let release = manifest(entry("models/main", body: payload))
        let wrong = Data("wrong!".utf8)
        let setup = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: release), Response(body: wrong),
                                                   Response(body: payload)))
        await setup.start()?.value
        let target = root.appending(path: "models/main")
        #expect(setup.failure == .hash && !setup.allDone)
        #expect(!FileManager.default.fileExists(atPath: target.path))
        #expect(!FileManager.default.fileExists(atPath: root.appending(path: "installed.json").path))
        #expect(!FileManager.default.fileExists(atPath: cache(payload).path))
        #expect(!FileManager.default.fileExists(atPath: cache(payload).appendingPathExtension("part").path))

        setup.retry()
        await setup.start()?.value
        #expect(setup.allDone && setup.failure == nil)
        #expect(try Data(contentsOf: target) == payload)
        #expect(try recordedDigest(for: "models/main") == digest(payload))
        #expect(Stub.requests.count == 3)
        #expect(!FileManager.default.fileExists(atPath: cache(payload).path))
        #expect(!FileManager.default.fileExists(atPath: cache(payload).appendingPathExtension("part").path))
        try FileManager.default.removeItem(at: root)
    }

    @Test func firstRunKeepsCompletedItemsWhenLaterOneFails() async throws {
        let firstBody = Data("first".utf8)
        let secondBody = Data("second".utf8)
        let release = manifest(entry("models/first", body: firstBody), entry("models/second", body: secondBody))
        let setup = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: release), Response(body: firstBody),
                                                   Response(status: 0), Response(body: secondBody)))
        await setup.start()?.value
        #expect(setup.failure == .offline && !setup.allDone)
        #expect(try Data(contentsOf: root.appending(path: "models/first")) == firstBody)
        #expect(!FileManager.default.fileExists(atPath: root.appending(path: "models/second").path))
        #expect(try recordedDigests() == ["models/first": digest(firstBody)])

        setup.retry()
        await setup.start()?.value
        #expect(setup.allDone && setup.failure == nil)
        let expected = ["models/first": digest(firstBody), "models/second": digest(secondBody)]
        #expect(try recordedDigests() == expected)
        let requested = Stub.requests.map { $0.url?.lastPathComponent }
        #expect(requested == ["manifest.json", "first.bin", "second.bin", "second.bin"])
        let secondCache = cache(secondBody)
        #expect(!FileManager.default.fileExists(atPath: secondCache.path))
        #expect(!FileManager.default.fileExists(atPath: secondCache.appendingPathExtension("part").path))
        try FileManager.default.removeItem(at: root)
    }

    private func recordedDigests() throws -> [String: String] {
        let receipt = root.appending(path: "installed.json")
        return try JSONDecoder().decode([String: String].self, from: Data(contentsOf: receipt))
    }

    private func recordedDigest(for id: String) throws -> String? {
        let recorded = try recordedDigests()
        return recorded[id]
    }

    private func cache(_ body: Data) -> URL {
        root.appending(path: ".\(digest(body))")
    }

    private func digest(_ body: Data) -> String {
        SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
    }
}
