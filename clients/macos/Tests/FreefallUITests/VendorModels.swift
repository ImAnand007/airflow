import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import Foundation
import Testing

@MainActor private func guideInSession(_ session: CoreSession) async -> Guide {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "en"))
    await guide.update(CoreStatus(), session: session)

    return guide
}

@Test @MainActor func listingModelsShowsAPendingStateUntilTheAnswerArrives() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideInSession(session)

    await guide.listModels(vendor: "groq")
    #expect(guide.isListingModels("groq"))
    #expect(guide.models(for: "groq").isEmpty)

    var status = CoreStatus()
    let line = #"{"v":1,"type":"models","vendor":"groq","ids":["llama-3.3-70b-versatile"]}"#
    status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))
    await guide.update(status, session: session)

    #expect(!guide.isListingModels("groq"))
    #expect(guide.models(for: "groq") == ["llama-3.3-70b-versatile"])
}

@Test @MainActor func theSameVendorIsAskedForModelsOnlyOnceWhilePending() async throws {
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let guide = await guideInSession(session)

    await guide.listModels(vendor: "groq")
    await guide.listModels(vendor: "groq")

    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [.modelsList(ModelsList(vendor: "groq"))])
}
