@testable import FreefallSetup
import Foundation
import Testing

@Suite(.serialized) struct PayloadSource {
    private func makeResources() throws -> URL {
        let resources = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        let payload = resources.appending(path: "Payload")
        try FileManager.default.createDirectory(at: payload, withIntermediateDirectories: true)
        return resources
    }

    @Test func bundledPayloadUsesItsFixedFolderAndIgnoresOverrides() throws {
        let resources = try makeResources()
        defer { try? FileManager.default.removeItem(at: resources) }
        let expected = Source.payload(resources.appending(path: "Payload"), release: "1.2.3")

        let hostedOverride = Source(environment: ["FREEFALL_SETUP_URL": "https://override.example/release"],
                                    bundled: "https://bundled.example/release", bundledPayload: true,
                                    resources: resources, release: "1.2.3")
        let fileOverride = Source(environment: ["FREEFALL_SETUP_URL": "file:///tmp/other"],
                                  bundled: nil, bundledPayload: true, resources: resources, release: "1.2.3")

        #expect(hostedOverride == expected)
        #expect(fileOverride == expected)
    }

    @Test func bundledPayloadFailsClosedWithoutItsFolder() throws {
        let resources = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: resources) }
        try FileManager.default.createDirectory(at: resources, withIntermediateDirectories: true)

        #expect(Source(environment: [:], bundled: nil, bundledPayload: true,
                       resources: resources, release: "1.2.3") == .invalid)
        #expect(Source(environment: [:], bundled: nil, bundledPayload: true,
                       resources: nil, release: "1.2.3") == .invalid)
        #expect(Source(environment: [:], bundled: nil, bundledPayload: true,
                       resources: URL(string: "https://example.invalid/resources")!, release: "1.2.3") == .invalid)

        try Data("not a folder".utf8).write(to: resources.appending(path: "Payload"))
        #expect(Source(environment: [:], bundled: nil, bundledPayload: true,
                       resources: resources, release: "1.2.3") == .invalid)
    }

    @Test func bundledPayloadFailsClosedWithoutRelease() throws {
        let resources = try makeResources()
        defer { try? FileManager.default.removeItem(at: resources) }

        for release in [nil, "", "   "] {
            let source = Source(environment: [:], bundled: nil, bundledPayload: true,
                                resources: resources, release: release)
            #expect(source == .invalid)
        }
    }

    @Test func hostedSourceRejectsFileURLsAndKeepsBundledFallback() {
        let bundled = URL(string: "https://bundled.example/release")!
        let override = URL(string: "https://override.example/release")!

        #expect(Source(environment: ["FREEFALL_SETUP_URL": "file:///tmp/payload"], bundled: nil) == .invalid)
        #expect(Source(environment: [:], bundled: "file:///tmp/payload") == .invalid)
        let overrideSource = Source(environment: ["FREEFALL_SETUP_URL": override.absoluteString],
                                    bundled: bundled.absoluteString)
        #expect(overrideSource == .folder(override))
        #expect(Source(environment: [:], bundled: bundled.absoluteString) == .folder(bundled))
        #expect(Source(environment: [:], bundled: nil) == .development)
    }

    @Test func falseBundledMarkerPreservesHostedSelection() throws {
        let resources = try makeResources()
        defer { try? FileManager.default.removeItem(at: resources) }
        let bundled = URL(string: "https://bundled.example/release")!

        let source = Source(environment: [:], bundled: bundled.absoluteString, bundledPayload: false,
                            resources: resources, release: "1.2.3")

        #expect(source == .folder(bundled))
    }
}
