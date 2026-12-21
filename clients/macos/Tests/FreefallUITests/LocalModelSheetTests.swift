import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import Foundation
import Testing

@MainActor private func guideForModels(_ session: CoreSession) async -> Guide {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "en"))
    await guide.update(CoreStatus(), session: session)

    return guide
}

@Test @MainActor func retryingAListingHidesOldModelsUntilTheFreshAnswerArrives() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideForModels(session)
    var status = CoreStatus()
    status.apply(.models(Models(vendor: "groq", ids: ["old-model"])))
    await guide.update(status, session: session)

    await guide.listModels(vendor: "groq")
    #expect(guide.isListingModels("groq"))
    #expect(guide.models(for: "groq").isEmpty)

    await guide.update(status, session: session)
    #expect(guide.isListingModels("groq"))
    #expect(guide.models(for: "groq").isEmpty)

    status.apply(.models(Models(vendor: "groq", ids: ["fresh-model"])))
    await guide.update(status, session: session)
    #expect(!guide.isListingModels("groq"))
    #expect(guide.models(for: "groq") == ["fresh-model"])

    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [.modelsList(ModelsList(vendor: "groq"))])
}

@Test @MainActor func aRetryThatReturnsTheSameModelsStillFinishesLoading() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideForModels(session)
    var status = CoreStatus()
    status.apply(.models(Models(vendor: "ollama", ids: ["qwen3"])))
    await guide.update(status, session: session)

    await guide.listModels(vendor: "ollama")
    #expect(guide.isListingModels("ollama"))

    status.apply(.models(Models(vendor: "ollama", ids: ["qwen3"])))
    await guide.update(status, session: session)
    #expect(!guide.isListingModels("ollama"))
    #expect(guide.models(for: "ollama") == ["qwen3"])
}

@Test @MainActor func anEmptyListingFinishesLoadingWithNoModels() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideForModels(session)
    var status = CoreStatus()

    await guide.listModels(vendor: "ollama")
    status.apply(.models(Models(vendor: "ollama", ids: [])))
    await guide.update(status, session: session)

    #expect(!guide.isListingModels("ollama"))
    #expect(guide.models(for: "ollama").isEmpty)
}

@Test @MainActor func stoppingTheCoreClearsAPendingListing() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideForModels(session)
    await guide.listModels(vendor: "ollama")
    #expect(guide.isListingModels("ollama"))

    var stopped = CoreStatus()
    stopped.apply(.bye)
    await guide.update(stopped, session: session)

    #expect(!guide.isListingModels("ollama"))
}

@Test(.timeLimit(.minutes(1))) @MainActor
func listingAfterDisconnectClearsPendingAndHidesStaleModels() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    let guide = await guideForModels(session)

    pipe.receive(Data(#"{"v":1,"type":"models","vendor":"ollama","ids":["stale-model"]}"#.utf8))
    let listed = try #require(await updates.next())
    await guide.update(listed, session: session)
    #expect(guide.models(for: "ollama") == ["stale-model"])

    await pipe.close()
    let ended = try #require(await updates.next())
    await guide.update(ended, session: session)

    #expect(guide.models(for: "ollama").isEmpty)
    await guide.listModels(vendor: "ollama")
    #expect(!guide.isListingModels("ollama"))
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(!sent.contains(.modelsList(ModelsList(vendor: "ollama"))))
}

@Test(.timeLimit(.minutes(1))) @MainActor
func listingAfterAnEndedSessionClearsThePendingRequest() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()
    let guide = await guideForModels(session)

    await pipe.close()
    _ = try #require(await updates.next())
    await guide.listModels(vendor: "ollama")

    #expect(!guide.isListingModels("ollama"))
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(!sent.contains(.modelsList(ModelsList(vendor: "ollama"))))
}
