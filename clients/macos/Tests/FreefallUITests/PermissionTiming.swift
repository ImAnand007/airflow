import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

@MainActor
@Suite struct PermissionTiming {
    private let pipe = MemoryTransport()
    private let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                              strings: Strings(language: "es"))

    private func readyStatus() throws -> CoreStatus {
        let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
        let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
        let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: [[String: Any]]])
        let ready = try #require(groups["core_to_client"]?.first { $0["type"] as? String == "ready" })
        let line = try JSONSerialization.data(withJSONObject: ready)
        var status = CoreStatus()
        status.apply(try #require(try CoreMessage.decode(line: line)))
        return status
    }

    private func commands() async throws -> [ClientMessage] {
        try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    }

    @Test func microphoneGrantAloneCannotPrimeAnAccessibilityDenial() async throws {
        let session = CoreSession(transport: pipe)
        let ready = try readyStatus()
        await guide.update(ready, session: session)
        guide.microphone = true
        guide.inputMonitoring = true
        await guide.refreshPermissions()
        #expect(try await commands().isEmpty)

        guide.accessibility = true
        await guide.refreshPermissions()
        await guide.update(ready, session: session)
        #expect(try await commands() == [.permissionsCheck])

        guide.accessibility = false
        await guide.refreshPermissions()
        #expect(try await commands() == [.permissionsCheck])
        guide.accessibility = true
        await guide.refreshPermissions()
        #expect(try await commands() == [.permissionsCheck, .permissionsCheck])
    }

    @Test func alreadyGrantedChecksExactlyOnceAtHandshake() async throws {
        guide.microphone = true
        guide.accessibility = true
        guide.inputMonitoring = true
        await guide.refreshPermissions()
        #expect(try await commands().isEmpty)
        let session = CoreSession(transport: pipe)
        let ready = try readyStatus()
        await guide.update(ready, session: session)
        await guide.update(ready, session: session)
        #expect(try await commands() == [.permissionsCheck])
    }
}
