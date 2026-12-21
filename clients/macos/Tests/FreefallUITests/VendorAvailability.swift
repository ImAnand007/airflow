import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private func vendorStatus(
    gemini: Bool = false,
    key: Bool = false,
    vercel: Bool = false,
    openai: Bool = false
) throws -> CoreStatus {
    let line = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"en","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"none"},"languages":["en"],"accounts":{"claude":false,"# +
        #""chatgpt":false,"key":true,"vendors":[\#(vendorList(gemini: gemini, key: key, vercel: vercel, openai: openai))]}}"#
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))
    return status
}

private func accountsEvent(
    chatgpt: Bool = false,
    gemini: Bool = false,
    key: Bool = false,
    vercel: Bool = false,
    openai: Bool = false
) throws -> CoreMessage {
    let line = #"{"v":1,"type":"accounts","accounts":{"claude":false,"chatgpt":\#(chatgpt ? "true" : "false"),"# +
        #""key":true,"vendors":[\#(vendorList(gemini: gemini, key: key, vercel: vercel, openai: openai))]}}"#
    return try #require(try CoreMessage.decode(line: Data(line.utf8)))
}

private func vendorList(gemini: Bool, key: Bool, vercel: Bool, openai: Bool) -> String {
    [
        #"{"name":"gemini","key_env":"GEMINI_API_KEY","local":false,"usable":\#(gemini ? "true" : "false")}"#,
        #"{"name":"key","key_env":"OPENROUTER_API_KEY","local":false,"usable":\#(key ? "true" : "false")}"#,
        #"{"name":"vercel","key_env":"AI_GATEWAY_API_KEY","local":false,"usable":\#(vercel ? "true" : "false")}"#,
        #"{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":\#(openai ? "true" : "false")}"#,
        #"{"name":"ollama","key_env":null,"local":true,"usable":true}"#,
    ].joined(separator: ",")
}

@MainActor
private func guideWithStatus(
    _ status: CoreStatus,
    pipe: MemoryTransport = MemoryTransport()
) async -> (Guide, CoreSession, MemoryTransport) {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                      strings: Strings(language: "en"))
    let session = CoreSession(transport: pipe)
    await guide.update(status, session: session)
    return (guide, session, pipe)
}

@MainActor
private func isUsable(_ guide: Guide, _ vendorName: String) -> Bool {
    guide.vendors.first { $0.name == vendorName }?.usable ?? false
}

@Suite struct VendorAvailability {
    @Test func vendorAvailabilityWithUsabilityKeepsIdentityFields() throws {
        let json = #"{"name":"gemini","key_env":"GEMINI_API_KEY","local":false,"usable":false}"#
        let vendor = try JSONDecoder().decode(Vendor.self, from: Data(json.utf8))

        let changed = vendor.withUsability(true)

        #expect(changed.name == vendor.name)
        #expect(changed.keyEnv == vendor.keyEnv)
        #expect(changed.local == vendor.local)
        #expect(changed.usable)
        #expect(!vendor.usable)
    }

    @Test @MainActor func vendorAvailabilityExplicitGatewaySavesUnlockLiveSelection() async throws {
        let status = try vendorStatus()
        let (guide, _, pipe) = await guideWithStatus(status)

        #expect(!isUsable(guide, "gemini"))
        guide.setVendorUsability(true, for: .gemini)
        guide.setVendorUsability(true, for: .key)
        guide.setVendorUsability(true, for: .vercel)

        #expect(isUsable(guide, "gemini"))
        #expect(isUsable(guide, "key"))
        #expect(isUsable(guide, "vercel"))
        #expect(!isUsable(guide, "openai"))
        #expect(isUsable(guide, "ollama"))

        let decision = await chooseLiveConversation(guide, .gemini)

        #expect(decision == .select(.gemini))
        let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
        #expect(sent == [.settingsSet(Changes(\.conversation, Conversation.gemini))])
    }

    @Test @MainActor func vendorAvailabilitySelectionDoesNotInferUsability() async throws {
        let status = try vendorStatus()
        let (guide, _, _) = await guideWithStatus(status)

        await guide.select(Changes(\.account, Account.gemini))
        guide.setVendorUsability(true, for: Account("openai"))

        #expect(!isUsable(guide, "gemini"))
        #expect(!isUsable(guide, "openai"))
        let decision = await chooseLiveConversation(guide, .gemini)
        #expect(decision == .missingKey(.gemini))
    }

    @Test @MainActor func vendorAvailabilityDisconnectClearsEveryKeyVendorAndKeepsLocalAndCLIExcluded() async throws {
        let status = try vendorStatus(gemini: true, key: true, vercel: true, openai: true)
        let (guide, _, _) = await guideWithStatus(status)

        for account in [Account.gemini, .key, .vercel, Account("openai")] {
            guide.setVendorUsability(false, for: account)
        }
        guide.setVendorUsability(false, for: Account("ollama"))
        guide.setVendorUsability(false, for: .claude)
        guide.setVendorUsability(false, for: .chatgpt)
        guide.setVendorUsability(true, for: Account("openai"))

        #expect(!isUsable(guide, "gemini"))
        #expect(!isUsable(guide, "key"))
        #expect(!isUsable(guide, "vercel"))
        #expect(!isUsable(guide, "openai"))
        #expect(isUsable(guide, "ollama"))
        #expect(guide.usabilityOverrides[Account("ollama").rawValue] == nil)
        #expect(guide.usabilityOverrides[Account.claude.rawValue] == nil)
        #expect(guide.usabilityOverrides[Account.chatgpt.rawValue] == nil)
    }

    @Test @MainActor func vendorAvailabilityExplicitDisconnectBlocksLiveSelection() async throws {
        let status = try vendorStatus(gemini: true, key: true, vercel: true)
        let (guide, _, pipe) = await guideWithStatus(status)

        guide.setVendorUsability(false, for: .gemini)

        #expect(!isUsable(guide, "gemini"))
        #expect(isUsable(guide, "key"))
        #expect(isUsable(guide, "vercel"))
        let decision = await chooseLiveConversation(guide, .gemini)
        #expect(decision == .missingKey(.gemini))
        let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
        #expect(sent.isEmpty)
    }

    @Test @MainActor func vendorAvailabilityAuthoritativeAccountsUpdateClearsOverrides() async throws {
        let status = try vendorStatus()
        let (guide, session, _) = await guideWithStatus(status)
        guide.setVendorUsability(true, for: .gemini)
        guide.setVendorUsability(true, for: .key)
        guide.setVendorUsability(true, for: .vercel)

        var authoritative = status
        authoritative.apply(try accountsEvent(chatgpt: true))
        await guide.update(authoritative, session: session)

        #expect(!isUsable(guide, "gemini"))
        #expect(!isUsable(guide, "key"))
        #expect(!isUsable(guide, "vercel"))

        var refreshed = authoritative
        refreshed.apply(try accountsEvent(chatgpt: true, gemini: true))
        await guide.update(refreshed, session: session)

        #expect(isUsable(guide, "gemini"))
        #expect(!isUsable(guide, "vercel"))
    }

    @Test @MainActor func vendorAvailabilitySessionChangeClearsOverrides() async throws {
        let status = try vendorStatus()
        let (guide, session, _) = await guideWithStatus(status)
        guide.setVendorUsability(true, for: .gemini)

        await guide.update(status, session: session)
        #expect(isUsable(guide, "gemini"))

        let replacement = CoreSession(transport: MemoryTransport())
        await guide.update(status, session: replacement)

        #expect(!isUsable(guide, "gemini"))
    }

    @Test @MainActor func vendorAvailabilityClearingOneOverrideKeepsTheOthers() async throws {
        let status = try vendorStatus()
        let (guide, _, _) = await guideWithStatus(status)
        guide.setVendorUsability(true, for: .gemini)
        guide.setVendorUsability(true, for: .vercel)

        guide.clearVendorUsability(for: .gemini)

        #expect(!isUsable(guide, "gemini"))
        #expect(isUsable(guide, "vercel"))
    }
}
