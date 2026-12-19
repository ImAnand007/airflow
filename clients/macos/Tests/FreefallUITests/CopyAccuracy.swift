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

@Test func privacySettingsNameWhatStaysLocalInsteadOfEverything() {
    let pair = Copy.privacyHint.translations

    #expect(!pair.en.localizedCaseInsensitiveContains("never leaves"))
    #expect(!pair.es.localizedCaseInsensitiveContains("nunca sale"))
    #expect(pair.en.localizedCaseInsensitiveContains("private"))
    #expect(pair.es.localizedCaseInsensitiveContains("privad"))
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

@Test func privatePlaceHintNamesContentAsWhatStaysLocal() {
    let pair = Copy.privateHint.translations

    #expect(!pair.en.localizedCaseInsensitiveContains("never reach"))
    #expect(!pair.es.localizedCaseInsensitiveContains("nunca van"))
    #expect(pair.en.localizedCaseInsensitiveContains("content"))
    #expect(pair.es.localizedCaseInsensitiveContains("contenido"))
}

@Test func plannerConsentLimitsThePrivateAppGuaranteeToContent() {
    let strings = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(strings.intelligence(.consent).contains("private app content"))
    #expect(spanish.intelligence(.consent).contains("contenido de las apps privadas"))
}

@Test func browserCommandsCopyNamesCloudProcessingAndHiddenPages() {
    let pair = Copy.browserCommandsHint.translations

    #expect(pair.en.localizedCaseInsensitiveContains("browser address"))
    #expect(pair.en.localizedCaseInsensitiveContains("cloud"))
    #expect(pair.en.localizedCaseInsensitiveContains("process the command"))
    #expect(pair.en.localizedCaseInsensitiveContains("hidden"))
    #expect(pair.en.localizedCaseInsensitiveContains("blocked sites stay blocked"))
    #expect(!pair.en.localizedCaseInsensitiveContains("bypass"))
    #expect(pair.es.localizedCaseInsensitiveContains("dirección del navegador"))
    #expect(pair.es.localizedCaseInsensitiveContains("nube"))
    #expect(pair.es.localizedCaseInsensitiveContains("procese la orden"))
    #expect(pair.es.localizedCaseInsensitiveContains("oculta"))
    #expect(pair.es.localizedCaseInsensitiveContains("bloqueados siguen bloqueados"))
    #expect(!pair.es.localizedCaseInsensitiveContains("evad"))
}
