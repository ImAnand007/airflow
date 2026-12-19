import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

private func panelSettings(_ activation: Activation, holdKey: HoldKey) throws -> Settings {
    let record = #"{"language":"en","activation":"\#(activation.rawValue)","# +
        #""hold_key":"\#(holdKey.rawValue)","cloud":"auto","account":"key"}"#
    return try JSONDecoder().decode(Settings.self, from: Data(record.utf8))
}

@Test(arguments: Activation.allCases.flatMap { activation in
    HoldKey.allCases.map { (activation, $0) }
})
func panelShowsTheHoldKeyOnlyWhileActivationIsHold(_ activation: Activation, _ holdKey: HoldKey) throws {
    let strings = Strings(language: "en")
    let settings = try panelSettings(activation, holdKey: holdKey)
    let detail = strings.activationDetail(settings)

    if activation == .hold {
        #expect(detail.contains(strings.name(holdKey)))
    } else {
        #expect(!detail.contains(strings.name(holdKey)))
    }
}

@Test func panelWakeDetailShowsTheWakePhraseInsteadOfAHoldKey() throws {
    let settings = try panelSettings(.wake, holdKey: .option)

    let english = Strings(language: "en").activationDetail(settings)
    let spanish = Strings(language: "es-AR").activationDetail(settings)

    #expect(english == "Say “Hey Freefall” · Settings > General")
    #expect(spanish == "Decí «Hola Freefall» · Ajustes > General")
}

@Test func panelAlwaysDetailDescribesContinuousListeningInsteadOfShowingAHoldKey() throws {
    let settings = try panelSettings(.always, holdKey: .option)

    let english = Strings(language: "en").activationDetail(settings)
    let spanish = Strings(language: "es-AR").activationDetail(settings)

    #expect(english == "Listening continuously · Settings > General")
    #expect(spanish == "Escucha continua · Ajustes > General")
}

@Test func panelHoldDetailNamesTheSelectedKeyInBothLanguages() throws {
    let settings = try panelSettings(.hold, holdKey: .command)

    let english = Strings(language: "en").activationDetail(settings)
    let spanish = Strings(language: "es-AR").activationDetail(settings)

    #expect(english == "Hold right ⌘ and speak · Settings > General")
    #expect(spanish == "Mantené ⌘ derecha y hablá · Ajustes > General")
}

@Test(arguments: Activation.allCases)
func panelActivationDetailPointsToSettingsGeneralInBothLanguages(_ activation: Activation) throws {
    let settings = try panelSettings(activation, holdKey: .option)

    #expect(Strings(language: "en").activationDetail(settings).hasSuffix("Settings > General"))
    #expect(Strings(language: "es-AR").activationDetail(settings).hasSuffix("Ajustes > General"))
}
