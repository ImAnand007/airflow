import FreefallCore
import FreefallProtocol
import Foundation
import Testing

@Test(.timeLimit(.minutes(1))) func startingAClearRemovesThePreviousResultAndIgnoresDuplicates() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    await session.clearHistory()
    pipe.receive(Data(#"{"v":1,"type":"history_cleared","entries":4}"#.utf8))
    let cleared = try #require(await updates.next())
    #expect(cleared.historyClear == .cleared(HistorySummary(entries: 4)))
    #expect(cleared.historyCleared?.entries == 4)

    await session.clearHistory()
    await session.clearHistory()
    let pending = await session.status
    #expect(pending.historyClear == .clearing)
    #expect(pending.historyCleared == nil)
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.filter { $0 == .historyClear }.count == 2)
    await pipe.close()
}

@Test(.timeLimit(.minutes(1))) func aRefusedClearKeepsTheTransientErrorAndCanBeRetried() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    await session.clearHistory()
    pipe.receive(Data(#"{"v":1,"type":"error","message":"another command is already running","fatal":false}"#.utf8))
    let failed = try #require(await updates.next())
    #expect(failed.historyClear == .failed)
    #expect(failed.historyCleared == nil)
    #expect(failed.error?.message == "another command is already running")
    #expect(failed.error?.fatal == false)
    #expect(failed.errorUntil != nil)

    await session.clearHistory()
    pipe.receive(Data(#"{"v":1,"type":"history_cleared","entries":0}"#.utf8))
    let cleared = try #require(await updates.next())
    #expect(cleared.historyClear == .cleared(HistorySummary(entries: 0)))
    #expect(cleared.historyCleared?.entries == 0)
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.filter { $0 == .historyClear }.count == 2)
    await pipe.close()
}

@Test(.timeLimit(.minutes(1))) func disconnectClearsPendingAndDropsThePreviousResult() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    await session.clearHistory()
    pipe.receive(Data(#"{"v":1,"type":"history_cleared","entries":3}"#.utf8))
    let cleared = try #require(await updates.next())
    #expect(cleared.historyCleared?.entries == 3)

    await session.clearHistory()
    await pipe.close()
    let ended = try #require(await updates.next())
    #expect(ended.issue == .disconnected)
    #expect(ended.historyClear == .idle)
    #expect(ended.historyCleared == nil)
    #expect(await updates.next() == nil)

    await session.clearHistory()
    let commands = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(commands.filter { $0 == .historyClear }.count == 2)
    #expect(await session.status.historyClear == .idle)
}

@Test func anUnrelatedErrorKeepsTheLastClearResultAndItsTransientError() throws {
    var status = CoreStatus()
    status.apply(.historyCleared(HistorySummary(entries: 3)))
    let error = try #require(
        try CoreMessage.decode(line: Data(#"{"v":1,"type":"error","message":"microphone is busy","fatal":false}"#.utf8))
    )

    status.apply(error)

    #expect(status.historyClear == .cleared(HistorySummary(entries: 3)))
    #expect(status.historyCleared?.entries == 3)
    #expect(status.error?.message == "microphone is busy")
    #expect(status.errorUntil != nil)
}
