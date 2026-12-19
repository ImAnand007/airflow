@testable import FreefallSetup
import Foundation
import Testing

extension Downloads {
    @Test func manualExtrasWaitForAnExplicitRequest() async throws {
        let optional = entry("models/extra", body: body, required: false)
        let release = manifest(optional, entry("models/main", body: body))
        let payload = Response(body: body)
        let configuration = Stub.serve(Response(body: release), payload, payload, Response(body: release))
        let setup = Setup(source: .folder(folder), root: root, configuration: configuration)
        setup.chooseExtrasIndividually()
        await setup.start()?.value
        #expect(setup.allDone && setup.transfers.last?.phase == .waiting)
        #expect(setup.bytesDone == setup.total && Stub.requests.count == 2)
        await setup.downloadExtra("models/extra")?.value
        #expect(setup.transfers.last?.phase == .done && Stub.requests.count == 3)
        setup.checkForUpdates()
        await setup.start()?.value
        #expect(setup.allDone && Stub.requests.count == 4)
        try FileManager.default.removeItem(at: root)
    }

    @Test func requiredFirstAndOnlyChangedFilesAreFetched() async throws {
        let optional = entry("models/extra", body: body, required: false)
        let original = manifest(optional, entry("models/main", body: body))
        let payload = Response(body: body)
        let configuration = Stub.serve(Response(body: original), payload, payload)
        let setup = Setup(source: .folder(folder), root: root, configuration: configuration)
        var usableBeforeOptional = false
        setup.changed = {
            if setup.requiredDone && !setup.allDone { usableBeforeOptional = true }
        }
        await setup.start()?.value
        setup.changed = nil
        #expect(usableBeforeOptional && setup.allDone)
        #expect(Stub.requests.map { $0.url?.lastPathComponent } == ["manifest.json", "main.bin", "extra.bin"])
        let receipt = try Data(contentsOf: root.appending(path: "installed.json"))
        #expect(try JSONDecoder().decode([String: String].self, from: receipt).count == 2)

        let second = Setup(source: .folder(folder), root: root, configuration: Stub.serve(Response(body: original)))
        await second.start()?.value
        #expect(second.allDone && Stub.requests.count == 1)

        let replacement = Data("new".utf8)
        let update = manifest(optional, entry("models/main", body: replacement))
        let third = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: update), Response(body: replacement)))
        await third.start()?.value
        #expect(third.allDone && Stub.requests.count == 2)
        #expect(try Data(contentsOf: root.appending(path: "models/main")) == replacement)
        try FileManager.default.removeItem(at: root)
    }

    @Test func retryAfterOfflineAndPause() async throws {
        let release = manifest(entry("models/main", body: body))
        let configuration = Stub.serve(Response(status: 0), Response(body: release), Response(body: body))
        let setup = Setup(source: .folder(folder), root: root, configuration: configuration)
        await setup.start()?.value
        #expect(setup.failure == .offline && !setup.requiredDone)
        setup.retry()
        setup.pause()
        #expect(setup.paused)
        await setup.resume()?.value
        #expect(setup.allDone && setup.failure == nil)
        try FileManager.default.removeItem(at: root)
    }

    @Test func developmentSkipsSetup() async throws {
        let source = Source(environment: [:], bundled: nil)
        let setup = Setup(source: source, root: root, configuration: Stub.serve())
        await setup.start()?.value
        #expect(setup.allDone && Stub.requests.isEmpty)
        #expect(try FileManager.default.contentsOfDirectory(atPath: root.path).isEmpty)
        try FileManager.default.removeItem(at: root)
    }

    @Test func reportsSpaceShortfallBeforeFetching() async throws {
        let release = manifest(entry("models/main", body: body))
        let setup = Setup(source: .folder(folder), root: root, configuration: Stub.serve(Response(body: release)))
        setup.capacity = { _ in 1 }
        await setup.start()?.value
        #expect(setup.failure == .space(5) && Stub.requests.count == 1)
        try FileManager.default.removeItem(at: root)
    }

    @Test func optionalSpaceDoesNotBlockTheRequiredInstallation() async throws {
        let optional = entry("models/extra", body: body, required: false)
        let release = manifest(optional, entry("models/main", body: body))
        let configuration = Stub.serve(Response(body: release), Response(body: body))
        let setup = Setup(source: .folder(folder), root: root, configuration: configuration)
        setup.capacity = { _ in Stub.requests.count == 1 ? 6 : 0 }
        await setup.start()?.value
        #expect(setup.requiredDone && !setup.allDone)
        #expect(setup.failure == .space(6))
        #expect(Stub.requests.last?.url?.lastPathComponent == "main.bin")
        try FileManager.default.removeItem(at: root)
    }

    @Test func archiveIsExchangedOnlyAfterSuccessfulExtraction() async throws {
        let runtime = root.appending(path: "runtime")
        let version = runtime.appending(path: "VERSION")
        try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: false)
        try Data("old".utf8).write(to: version)
        let invalid = manifest(entry("runtime", body: body))
        let broken = Setup(source: .folder(folder), root: root,
                           configuration: Stub.serve(Response(body: invalid), Response(body: body)))
        await broken.start()?.value
        #expect(broken.failure == .unpack)
        #expect(try String(contentsOf: version, encoding: .utf8) == "old")

        let archive = try makeArchive()
        let release = manifest(entry("runtime", body: archive))
        let setup = Setup(source: .folder(folder), root: root,
                          configuration: Stub.serve(Response(body: release), Response(body: archive)))
        await setup.start()?.value
        #expect(setup.allDone)
        #expect(try String(contentsOf: version, encoding: .utf8) == "new")
        try FileManager.default.removeItem(at: root)
    }

    private func makeArchive() throws -> Data {
        try Data("new".utf8).write(to: root.appending(path: "VERSION"))
        let tar = Process()
        tar.executableURL = URL(filePath: "/usr/bin/tar")
        tar.currentDirectoryURL = root
        tar.arguments = ["-cJf", "runtime.tar.xz", "VERSION"]
        try tar.run()
        tar.waitUntilExit()
        try #require(tar.terminationStatus == 0)
        return try Data(contentsOf: root.appending(path: "runtime.tar.xz"))
    }
}

@Test func remainingTimeUsesSmoothedThroughput() throws {
    var rate = Rate()
    rate.record(0, at: 0)
    rate.record(100, at: 1)
    rate.record(400, at: 2)
    #expect(rate.bytesPerSecond > 100 && rate.bytesPerSecond < 300)
    let seconds = try #require(rate.remaining(3000))
    #expect(seconds > 10 && seconds < 30)
}
