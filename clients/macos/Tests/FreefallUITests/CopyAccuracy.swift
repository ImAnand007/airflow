import Foundation
@testable import FreefallUI
import Testing

@Test func microphonePermissionDetailDoesNotClaimTheKeyIsAlwaysHeld() {
    let english = Strings(language: "en").copy(.microphone).localizedLowercase
    let spanish = Strings(language: "es-AR").copy(.microphone).localizedLowercase

    #expect(!english.contains("hold"))
    #expect(!spanish.contains("apretada"))
    #expect(!spanish.contains("manten"))
    #expect(english.contains("voice"))
    #expect(spanish.contains("voz"))
}

@Test func inputMonitoringDetailLimitsTheHoldKeyToHoldToTalk() {
    let english = Strings(language: "en").text(.inputMonitoringPurpose).localizedLowercase
    let spanish = Strings(language: "es-AR").text(.inputMonitoringPurpose).localizedLowercase

    #expect(english.contains("stop"))
    #expect(english.contains("hold key"))
    #expect(english.contains("when"))
    #expect(spanish.contains("frenar"))
    #expect(spanish.contains("tecla para hablar"))
    #expect(spanish.contains("cuando"))
}

@Test func onboardingPrivacyPointsToTheLocalToggleInsteadOfNone() {
    let english = Strings(language: "en").text(.privacy)
    let spanish = Strings(language: "es-AR").text(.privacy)

    #expect(english.contains("Only on this Mac"))
    #expect(!english.localizedCaseInsensitiveContains("choose none"))
    #expect(spanish.contains("Solo en esta Mac"))
    #expect(!spanish.localizedCaseInsensitiveContains("ninguna"))
}

@Test func apiKeyOptionDescribesItsStorageWithoutASpeedSuperlative() {
    let pair = Copy.keyHint.translations

    #expect(!pair.en.localizedCaseInsensitiveContains("fastest"))
    #expect(!pair.es.localizedCaseInsensitiveContains("más rápida"))
    #expect(pair.en.localizedCaseInsensitiveContains("keychain"))
    #expect(pair.es.localizedCaseInsensitiveContains("llavero"))
}

@Test func localOptionDoesNotPromiseThatNothingLeaves() {
    let pair = Copy.localHint.translations

    #expect(!pair.en.localizedCaseInsensitiveContains("nothing leaves"))
    #expect(!pair.es.localizedCaseInsensitiveContains("nada sale"))
}

@Test func aboutNamesAudioAsWhatStaysLocal() {
    let pair = Copy.aboutHint.translations

    #expect(pair.en.localizedCaseInsensitiveContains("audio"))
    #expect(pair.es.localizedCaseInsensitiveContains("audio"))
}

@Test func plannerConsentNamesAudioAsWhatStaysLocal() {
    let strings = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(strings.intelligence(.consent).localizedCaseInsensitiveContains("audio"))
    #expect(spanish.intelligence(.consent).localizedCaseInsensitiveContains("audio"))
    #expect(!strings.intelligence(.consent).localizedCaseInsensitiveContains("private"))
}

@Test func everyPromiseThatTheVoiceStaysNamesTheLiveConversation() {
    let promises = [Copy.intro0.translations, Copy.aboutHint.translations, IntelligenceLabel.consent.translations]

    for promise in promises {
        #expect(promise.en.contains("on this Mac unless you start a live conversation"))
        #expect(promise.es.contains("en esta Mac, salvo que inicies una conversación en vivo"))
    }
}

@Test func plannerConsentSaysALiveConversationCanSendPicturesInControlsModeToo() {
    let consent = IntelligenceLabel.consent.translations

    #expect(!consent.en.contains("only API and gateway planners"))
    #expect(!consent.es.contains("solo los planificadores"))
    #expect(consent.en.contains("pictures of the window to its provider, also in controls mode"))
    #expect(consent.es.contains("imágenes de la ventana a su proveedor, también en modo controles"))
}
