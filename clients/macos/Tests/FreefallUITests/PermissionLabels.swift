import Foundation
@testable import FreefallUI
import Testing

@Test func permissionButtonsHaveUniqueContextualLabelsInEnglish() {
    let strings = Strings(language: "en")
    let buttons = [
        Permission(kind: .microphone, granted: false, needsSettings: false),
        Permission(kind: .accessibility, granted: false, needsSettings: false),
        Permission(kind: .inputMonitoring, granted: false, needsSettings: false),
    ].map { $0.accessibility(in: strings) }

    #expect(Set(buttons.map(\.identifier)).count == 3)
    #expect(Set(buttons.map(\.label)).count == 3)
    #expect(buttons.map(\.label) == ["Allow Microphone", "Allow Accessibility", "Allow Input Monitoring"])
    #expect(buttons.allSatisfy { $0.value == "Not allowed" })
}

@Test func permissionButtonsHaveUniqueContextualLabelsInSpanish() {
    let strings = Strings(language: "es-AR")
    let buttons = [
        Permission(kind: .microphone, granted: false, needsSettings: false),
        Permission(kind: .accessibility, granted: false, needsSettings: false),
        Permission(kind: .inputMonitoring, granted: false, needsSettings: false),
    ].map { $0.accessibility(in: strings) }

    #expect(Set(buttons.map(\.identifier)).count == 3)
    #expect(Set(buttons.map(\.label)).count == 3)
    #expect(
        buttons.map(\.label) == [
            "Permitir Micrófono", "Permitir Accesibilidad", "Permitir Monitorización de entrada"
        ])
    #expect(buttons.allSatisfy { $0.value == "Sin permiso" })
}

@Test func refusedMicrophonePointsToSettingsWithItsOwnLabel() {
    let strings = Strings(language: "en")
    let action = Permission(kind: .microphone, granted: false, needsSettings: true).accessibility(in: strings)

    #expect(action.identifier == "permission.microphone.settings")
    #expect(action.label == "Open Settings for Microphone")
    #expect(action.value == "Not allowed")
}

@Test func grantedPermissionsExposeTheirNameAndState() {
    let strings = Strings(language: "en")
    let permissions = [
        Permission(kind: .microphone, granted: true, needsSettings: false),
        Permission(kind: .accessibility, granted: true, needsSettings: false),
        Permission(kind: .inputMonitoring, granted: true, needsSettings: false),
    ].map { $0.accessibility(in: strings) }

    #expect(permissions.map(\.label) == ["Microphone", "Accessibility", "Input Monitoring"])
    #expect(permissions.allSatisfy { $0.value == "Granted" })
    #expect(Set(permissions.map(\.identifier)).count == 3)
    #expect(permissions.allSatisfy { $0.identifier.hasSuffix(".state") })
}

@Test func onboardingIntroductionSaysWhereTheVoiceStays() {
    let english = Strings(language: "en").copy(.intro0)
    let spanish = Strings(language: "es").copy(.intro0)

    #expect(english.hasSuffix("Your voice stays on this Mac unless you start a live conversation."))
    #expect(spanish.hasSuffix("Tu voz se queda en esta Mac, salvo que inicies una conversación en vivo."))
}
