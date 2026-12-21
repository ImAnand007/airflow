import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

func settingsStatus(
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
