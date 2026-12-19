import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import Foundation
import Testing

@Test @MainActor func plannerSelectionWaitsForHandshake() async throws {
    let strings = Strings(language: "es-AR")
    let unused = URL(filePath: "/unused")
    let setup = Setup(source: .development, root: unused)
    let guide = Guide(setup: setup, strings: strings)
    let selection = try #require(guide.planner.choices.first { $0.changes.account == Account.none })
    await guide.select(selection.changes)
    #expect(guide.planner.choices.first(where: \.checked)?.title == "Ninguna")
    #expect(!guide.ready)

    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = CoreStatus()
    await guide.update(status, session: session)
    #expect(await pipe.sent.isEmpty)
    #expect(guide.planner.choices.first(where: \.checked)?.changes == selection.changes)
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
    let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: [[String: Any]]])
    let ready = try #require(groups["core_to_client"]?.first { $0["type"] as? String == "ready" })
    let line = try JSONSerialization.data(withJSONObject: ready)
    status.apply(try #require(try CoreMessage.decode(line: line)))
    await guide.update(status, session: session)
    await guide.update(status, session: session)
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [.settingsSet(selection.changes)])
    #expect(guide.ready)

    let blocked = Guide(setup: Setup(source: .invalid, root: unused), strings: strings)
    await blocked.update(status, session: session)
    #expect(!blocked.ready)
}
