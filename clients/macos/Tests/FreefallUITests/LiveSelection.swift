import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private func readyStatus(
    language: String = "en",
    conversation: String = "off",
    failed: Bool = false,
    gemini: Bool = false,
    openai: Bool = false,
    state: CoreState? = nil
) throws -> CoreStatus {
    let line = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"\#(language)","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"key","conversation":"\#(conversation)","# +
        #""conversation_failed":\#(failed ? "true" : "false")},"# +
        #""languages":["en"],"accounts":{"claude":false,"chatgpt":false,"key":true,"vendors":["# +
        #"{"name":"gemini","key_env":"GEMINI_API_KEY","local":false,"usable":\#(gemini ? "true" : "false")},"# +
        #"{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":\#(openai ? "true" : "false")}]}}"#
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))
    if let state { status.apply(.state(state)) }
    return status
}

private func settingsStatus(
    conversation: String,
    failed: Bool,
    warning: String? = nil,
    language: String = "en"
) throws -> CoreStatus {
    var status = CoreStatus()
    let line = #"{"v":1,"type":"settings","settings":{"language":"\#(language)","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"key","conversation":"\#(conversation)","# +
        #""conversation_failed":\#(failed ? "true" : "false")}}"#
    status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))
    if let warning {
        status.apply(.warning(warning))
    }
    return status
}

@Test @MainActor func failedConversationIsInactiveForGuideMenuAndBubble() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let session = CoreSession(transport: MemoryTransport())
    let failed = try readyStatus(conversation: "gemini", failed: true, gemini: true, state: .listening)
    let guide = Guide(setup: setup, strings: strings)
    await guide.update(failed, session: session)

    #expect(!guide.isConversing)
    #expect(!MenuModel(failed, strings: strings).isConversing)
    #expect(Message.live(failed, strings: strings) == .listening(""))

    let active = try readyStatus(conversation: "gemini", failed: false, gemini: true, state: .listening)
    #expect(active.settings?.isConversationActive == true)
    #expect(MenuModel(active, strings: strings).isConversing)
    #expect(Message.live(active, strings: strings) == .conversing("I'm listening"))
}

@Test @MainActor func liveWarningsLocalizeKnownCodesAndKeepOtherWarningsUntouched() async throws {
    let strings = ["en": Strings(language: "en"), "es": Strings(language: "es-AR")]
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let session = CoreSession(transport: MemoryTransport())

    for code in LiveWarningCode.allCases {
        for localized in strings.values {
            let message = localized.liveWarning(for: code.rawValue)
            #expect(message != code.rawValue)
            #expect(!message.isEmpty)
            #expect(localized.liveWarning(for: code.rawValue) == localized(code.phrase))

            var status = CoreStatus()
            status.apply(.warning(code.rawValue))
            let guide = Guide(setup: setup, strings: localized)
            await guide.update(status, session: session)
            #expect(guide.warning == message)
        }
    }

    let unrelated = "the trained selector is not installed"
    for localized in strings.values {
        #expect(localized.liveWarning(for: unrelated) == unrelated)
        var status = CoreStatus()
        status.apply(.warning(unrelated))
        let guide = Guide(setup: setup, strings: localized)
        await guide.update(status, session: session)
        #expect(guide.warning == unrelated)
    }
}

@Test func liveWarningsIgnoreUnknownMessagesThatMentionLiveConversation() {
    let english = Strings(language: "en")
    let message = "the live conversation history could not be saved"

    for code in LiveWarningCode.allCases {
        #expect(LiveWarnings.isLiveWarning(code.rawValue))
    }
    #expect(LiveWarnings.code(for: message) == nil)
    #expect(!LiveWarnings.isLiveWarning(message))
    #expect(english.liveWarning(for: message) == message)
    #expect(LiveWarnings.inlineReason(for: message, strings: english) == LiveWarnings.genericFailure(english))
    #expect(LiveWarnings.isLiveWarning("the live conversation failed and was stopped"))
}

@Test func liveFailureCopyNamesMicrophoneRejectedSetupAndRateLimitWait() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    let permissionEn = english.liveWarning(for: LiveWarningCode.permission.rawValue)
    let permissionEs = spanish.liveWarning(for: LiveWarningCode.permission.rawValue)
    #expect(permissionEn.localizedCaseInsensitiveContains("microphone"))
    #expect(!permissionEn.localizedCaseInsensitiveContains("screen"))
    #expect(permissionEs.localizedCaseInsensitiveContains("micrófono"))
    #expect(!permissionEs.localizedCaseInsensitiveContains("pantalla"))

    let setupEn = english.liveWarning(for: LiveWarningCode.setup.rawValue)
    let setupEs = spanish.liveWarning(for: LiveWarningCode.setup.rawValue)
    #expect(setupEn.localizedCaseInsensitiveContains("configuration"))
    #expect(setupEn.localizedCaseInsensitiveContains("rejected"))
    #expect(!setupEn.localizedCaseInsensitiveContains("turn freefall on"))
    #expect(setupEs.localizedCaseInsensitiveContains("configuración"))
    #expect(setupEs.localizedCaseInsensitiveContains("rechazó"))
    #expect(!setupEs.localizedCaseInsensitiveContains("encendé"))

    let quotaEn = english.liveWarning(for: LiveWarningCode.quota.rawValue)
    let quotaEs = spanish.liveWarning(for: LiveWarningCode.quota.rawValue)
    #expect(quotaEn.localizedCaseInsensitiveContains("wait"))
    #expect(quotaEs.localizedCaseInsensitiveContains("esperá"))
}

@Test func liveFailureReasonFallsBackToGenericWhenUnrelatedOrDismissed() throws {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let legacy = "the live conversation failed and was stopped"
    let unrelated = "the trained selector is not installed"

    #expect(LiveWarnings.inlineReason(for: "live.connection", strings: english)
        == english.liveWarning(for: "live.connection"))
    #expect(LiveWarnings.inlineReason(for: legacy, strings: english)
        == english.liveWarning(for: "live.session"))
    for warning in [unrelated, nil] as [String?] {
        let en = LiveWarnings.inlineReason(for: warning, strings: english)
        let es = LiveWarnings.inlineReason(for: warning, strings: spanish)
        #expect(en == LiveWarnings.genericFailure(english))
        #expect(es == LiveWarnings.genericFailure(spanish))
        #expect(en != es)
        #expect(en.localizedCaseInsensitiveContains("retry"))
        #expect(en.localizedCaseInsensitiveContains("off"))
        #expect(es.localizedCaseInsensitiveContains("reintent"))
        #expect(es.localizedCaseInsensitiveContains("apagada"))
    }

    let failed = try settingsStatus(conversation: "gemini", failed: true, warning: "live.key")
    let model = LiveStatusModel(failed, strings: english)
    #expect(model.selected == .gemini)
    #expect(model.isFailed)
    #expect(model.retryConversation == .gemini)
    #expect(model.failureOffersProviders)
    #expect(model.failureReason == english.liveWarning(for: "live.key"))

    let dismissed = LiveStatusModel(
        try settingsStatus(conversation: "gemini", failed: true), strings: english)
    #expect(dismissed.isFailed)
    #expect(dismissed.failureReason == LiveWarnings.genericFailure(english))
    #expect(dismissed.retryConversation == .gemini)
}

@Test @MainActor func liveSelectionBlocksMissingKeysAndAllowsOffAndSwitch() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let status = try readyStatus(gemini: false, openai: true)
    let guide = Guide(setup: setup, strings: strings)
    await guide.update(status, session: session)

    let blocked = await chooseLiveConversation(guide, .gemini)
    #expect(blocked == .missingKey(.gemini))
    let afterBlocked = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(afterBlocked.isEmpty)

    let off = await chooseLiveConversation(guide, .off)
    #expect(off == .select(.off))
    let switched = await chooseLiveConversation(guide, .openai)
    #expect(switched == .select(.openai))
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [
        .settingsSet(Changes(\.conversation, Conversation.off)),
        .settingsSet(Changes(\.conversation, Conversation.openai)),
    ])

    #expect(strings.liveMissingKeyReason(for: .gemini).contains("Providers"))
    #expect(Strings(language: "es-AR").liveMissingKeyReason(for: .openai).contains("Proveedores"))
}

@Test @MainActor func liveRetryResendsSameConversationAndDismissesStaleWarning() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    let ready = try readyStatus(conversation: "gemini", failed: true, gemini: true)
    pipe.receive(try encode(CoreMessage.ready(try #require(ready.capabilities))))
    let readySnapshot = try #require(await updates.next())
    pipe.receive(try encode(CoreMessage.warning("live.connection")))
    let warned = try #require(await updates.next())
    let guide = Guide(setup: setup, strings: strings)
    await guide.update(warned, session: session)
    #expect(guide.status.settings?.conversationFailed == true)
    #expect(guide.warning == strings.liveWarning(for: "live.connection"))

    let plan = await retryLiveConversation(guide)
    #expect(plan?.conversation == .gemini)
    #expect(plan?.dismissWarning == true)
    #expect(await session.status.warning == nil)
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent.contains(.settingsSet(Changes(\.conversation, Conversation.gemini))))

    #expect(guide.status.settings?.conversationFailed == true)
    #expect(!guide.isConversing)
    #expect(readySnapshot.settings?.conversationFailed == true)
    await pipe.close()
}

@Test @MainActor func liveSelectionDismissesWarningBeforeChangingConversation() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    let ready = try readyStatus(conversation: "off", gemini: true)
    pipe.receive(try encode(CoreMessage.ready(try #require(ready.capabilities))))
    _ = await updates.next()
    pipe.receive(try encode(CoreMessage.warning("live.connection")))
    let warned = try #require(await updates.next())
    let guide = Guide(setup: setup, strings: strings)
    await guide.update(warned, session: session)

    let decision = await chooseLiveConversation(guide, .gemini)

    #expect(decision == .select(.gemini))
    #expect(await session.status.warning == nil)
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent.last == .settingsSet(Changes(\.conversation, Conversation.gemini)))
    await pipe.close()
}

@Test @MainActor func liveSelectionLocalizesPostOpenErrors() async throws {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let messages = [
        "the live conversation failed and was stopped",
        "the microphone stopped delivering audio. Check the input device and start listening again",
    ]

    for message in messages {
        let en = english.liveWarning(for: message)
        let es = spanish.liveWarning(for: message)
        #expect(en != message)
        #expect(es != message)
        #expect(en != es)
        #expect(LiveWarnings.inlineReason(for: message, strings: english) == en)
        #expect(LiveWarnings.inlineReason(for: message, strings: spanish) == es)
        #expect(english.liveWarning(for: message) == LiveWarnings.inlineReason(for: message, strings: english))

        var status = CoreStatus()
        status.apply(.warning(message))
        let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")),
                          strings: english)
        let session = CoreSession(transport: MemoryTransport())
        await guide.update(status, session: session)
        #expect(guide.warning == en)
    }
}

@Test @MainActor func liveSelectionLeavesUnrelatedWarningUntouched() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await session.connect()
    var updates = await session.updates().makeAsyncIterator()
    _ = await updates.next()

    let ready = try readyStatus(conversation: "off", gemini: true)
    pipe.receive(try encode(CoreMessage.ready(try #require(ready.capabilities))))
    _ = await updates.next()
    let warning = "the live conversation history could not be saved"
    pipe.receive(try encode(CoreMessage.warning(warning)))
    let warned = try #require(await updates.next())
    let guide = Guide(setup: setup, strings: strings)
    await guide.update(warned, session: session)

    let decision = await chooseLiveConversation(guide, .gemini)

    #expect(decision == .select(.gemini))
    #expect(await session.status.warning == warning)
    #expect(guide.warning == warning)
    await pipe.close()
}

@Test func liveRetryLeavesUnrelatedWarningsUntouched() throws {
    let live = liveRetryPlan(for: try settingsStatus(
        conversation: "openai", failed: true, warning: "live.timeout"))
    #expect(live?.changes == Changes(\.conversation, Conversation.openai))
    #expect(live?.dismissWarning == true)

    let legacy = liveRetryPlan(for: try settingsStatus(
        conversation: "openai", failed: true, warning: "the live conversation failed and was stopped"))
    #expect(legacy?.dismissWarning == true)

    let unrelated = liveRetryPlan(for: try settingsStatus(
        conversation: "openai", failed: true, warning: "the trained selector is not installed"))
    #expect(unrelated?.changes == Changes(\.conversation, Conversation.openai))
    #expect(unrelated?.dismissWarning == false)

    let mention = liveRetryPlan(for: try settingsStatus(
        conversation: "openai", failed: true, warning: "the live conversation history could not be saved"))
    #expect(mention?.changes == Changes(\.conversation, Conversation.openai))
    #expect(mention?.dismissWarning == false)
    #expect(liveRetryPlan(for: try settingsStatus(conversation: "openai", failed: false)) == nil)
}

@Test func livePageExplainsServicePrivacyAndTranslation() throws {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let stopped = try readyStatus(conversation: "gemini", failed: false, gemini: true, state: .stopped)

    let en = LiveStatusModel(stopped, strings: english)
    let es = LiveStatusModel(stopped, strings: spanish)
    #expect(en.isServiceOff && es.isServiceOff)
    #expect(en.serviceNotice == english.liveServiceOffNotice)
    #expect(es.serviceNotice == spanish.liveServiceOffNotice)
    #expect(en.serviceNotice != es.serviceNotice)
    #expect(english.liveServiceOffNotice.localizedCaseInsensitiveContains("Freefall"))
    #expect(spanish.liveServiceOffNotice.localizedCaseInsensitiveContains("Freefall"))

    #expect(english.liveHowToNotice.localizedCaseInsensitiveContains("start"))
    #expect(english.liveHowToNotice.contains("Off"))
    #expect(spanish.liveHowToNotice.localizedCaseInsensitiveContains("empezar"))
    #expect(spanish.liveHowToNotice.contains("Apagada"))
    #expect(english.liveHowToNotice.localizedCaseInsensitiveContains("normal activation"))
    #expect(spanish.liveHowToNotice.localizedCaseInsensitiveContains("activación normal"))
    #expect(!english.liveHowToNotice.localizedCaseInsensitiveContains("hold key"))
    #expect(!spanish.liveHowToNotice.localizedCaseInsensitiveContains("tecla para hablar"))
    #expect(english.livePrivacyNotice.localizedCaseInsensitiveContains("provider"))
    #expect(english.livePrivacyNotice.localizedCaseInsensitiveContains("screen"))
    #expect(spanish.livePrivacyNotice.localizedCaseInsensitiveContains("proveedor"))
    #expect(spanish.livePrivacyNotice.localizedCaseInsensitiveContains("pantalla"))
}
