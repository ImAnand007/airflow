import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Foundation
import Testing

private let english = Strings(language: "en")
private let spanish = Strings(language: "es-AR")

private func failed(_ message: String) throws -> CoreStatus {
    var status = CoreStatus()
    status.apply(.error(try JSONDecoder().decode(
        Failure.self, from: JSONSerialization.data(withJSONObject: ["message": message, "fatal": false]))))
    return status
}

@MainActor private func panelLine(_ message: String, _ strings: Strings) throws -> String {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: strings)
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    guide.status = try failed(message)
    return PanelLines(guide: guide).subtitle(for: .resting)
}

@Test @MainActor func aCoreErrorIsReadInSpanishInTheBubbleAndThePanel() throws {
    let busy = "another command is already running"
    let shown = "Ya hay otro comando en curso."

    #expect(Message.live(try failed(busy), strings: spanish) == .failure(shown))
    #expect(try panelLine(busy, spanish) == shown)
    #expect(Message.live(try failed(busy), strings: english) == .failure(busy))
    #expect(try panelLine(busy, english) == busy)
}

@Test(arguments: CoreFailures.spanish.keys.sorted())
func everyKnownCoreMessageIsTranslatedWithWhatFollowsIt(_ opening: String) {
    let detailed = opening + " (press -> failed)"

    #expect(spanish.coreMessage(detailed) == CoreFailures.spanish[opening])
    #expect(english.coreMessage(detailed) == detailed)
}

@Test(arguments: ["RuntimeError", "OSError", "WireError", "ModelsError", "KeyError: 'name'", "DecodeFailure: no frames"])
func aNamedFailureIsNeverShownAsItsClassName(_ message: String) {
    #expect(english.coreMessage(message) == CoreFailures.unexpected.en)
    #expect(spanish.coreMessage(message) == CoreFailures.unexpected.es)
}

@Test func aNamedFailureThatHasItsOwnWayOutSaysIt() {
    #expect(english.coreMessage("ListenerStopping").contains("Try again in a moment"))
    #expect(spanish.coreMessage("ListenerStopping").contains("Probá de nuevo en un momento"))
    #expect(english.coreMessage("PermissionError").contains("Input Monitoring"))
    #expect(spanish.coreMessage("PermissionError").contains("Monitorización de entrada"))
}

@Test func aFailureOfTheLiveConversationKeepsItsOwnWords() {
    let message = "the live conversation failed and was stopped"

    #expect(spanish.coreMessage(message) == LiveWarningCode.session.phrase.es)
    #expect(english.coreMessage(message) == LiveWarningCode.session.phrase.en)
}

@Test(arguments: [
    "", "stopped", "El modelo no respondió. Revisá la conexión y probá de nuevo.",
    "Paré: este pedido llegó a su límite de US$2. Podés cambiarlo en Ajustes.",
    "The model did not answer. Check the connection and try again.",
    "Freefall: Settings", "no such file", "GitHub: page not found",
])
func aMessageAlreadyWrittenForThePersonIsLeftAsItIs(_ message: String) {
    #expect(english.coreMessage(message) == message)
    #expect(spanish.coreMessage(message) == message)
}
