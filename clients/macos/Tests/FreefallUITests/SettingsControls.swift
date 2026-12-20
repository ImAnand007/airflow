import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import Foundation
import Testing

private let readyWithVendors = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"en","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key"},"languages":["en"],"accounts":{"claude":false,"chatgpt":false,"key":true,"vendors":[{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":true},{"name":"ollama","key_env":null,"local":true,"usable":true}]}}"#

@Test @MainActor func newSettingsControlsSendTheirChanges() async throws {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                      strings: Strings(language: "en"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(readyWithVendors.utf8))))
    await guide.update(status, session: session)

    #expect(guide.vendors.map(\.name) == ["openai", "ollama"])

    await guide.select(Changes(\.mode, Mode.guide))
    await guide.select(Changes(\.speakReplies, false))
    await guide.select(Changes(\.conversation, Conversation.gemini))
    await guide.select(Changes(\.lookAlways, false))
    await guide.setKey(vendor: "openai", value: "sk-test")
    await guide.listModels(vendor: "openai")

    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent.contains(.settingsSet(Changes(\.mode, Mode.guide))))
    #expect(sent.contains(.settingsSet(Changes(\.speakReplies, false))))
    #expect(sent.contains(.settingsSet(Changes(\.conversation, Conversation.gemini))))
    #expect(sent.contains(.settingsSet(Changes(\.lookAlways, false))))
    #expect(sent.contains(.keySet(KeySet(vendor: "openai", value: "sk-test"))))
    #expect(sent.contains(.modelsList(ModelsList(vendor: "openai"))))
}

@Test @MainActor func vendorModelsArriveFromTheCore() async throws {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                      strings: Strings(language: "en"))
    let session = CoreSession(transport: MemoryTransport())
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(readyWithVendors.utf8))))
    status.apply(.models(FreefallProtocol.Models(vendor: "openai", ids: ["gpt-6", "gpt-6-mini"])))
    await guide.update(status, session: session)

    #expect(guide.models(for: "openai") == ["gpt-6", "gpt-6-mini"])
    #expect(guide.models(for: "ollama").isEmpty)
}
