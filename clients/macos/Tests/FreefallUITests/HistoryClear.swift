import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

@Test func clearHistoryPendingAndFailureCopyAreLocalized() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(english.copy(.clearingHistory) == "Clearing…")
    #expect(spanish.copy(.clearingHistory) == "Borrando…")
    #expect(english.copy(.clearHistoryFailed).contains("Try again"))
    #expect(spanish.copy(.clearHistoryFailed).contains("Volvé a intentar"))
}

@Test @MainActor func guideShowsPendingAndFailureStatesWithoutDuplicateClears() async throws {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "es-AR"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    await guide.update(CoreStatus(), session: session)

    await guide.clearHistory()
    #expect(guide.status.historyClear == .clearing)
    #expect(guide.status.historyCleared == nil)
    await guide.clearHistory()
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.filter { $0 == .historyClear }.count == 1)

    pipe.receive(Data(#"{"v":1,"type":"error","message":"another command is already running","fatal":false}"#.utf8))
    let failed = try #require(await updates.next())
    await guide.update(failed, session: session)
    #expect(guide.status.historyClear == .failed)
    #expect(guide.status.historyCleared == nil)
    await pipe.close()
}
