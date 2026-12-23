import AirflowCore
import AirflowProtocol
import AirflowSetup
@testable import AirflowUI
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
    #expect(Message.live(try failed(busy), strings: english) == .failure("Another request is still running."))
    #expect(try panelLine(busy, english) == "Another request is still running.")
}

@Test(arguments: CoreFailures.known.keys.sorted())
func everyKnownCoreMessageIsWrittenForThePersonInBothLanguages(_ opening: String) {
    let detailed = opening + " (press -> failed)"

    #expect(spanish.coreMessage(detailed) == CoreFailures.known[opening]?.es)
    #expect(english.coreMessage(detailed) == CoreFailures.known[opening]?.en)
    #expect(CoreFailures.known[opening]?.en.first?.isUppercase == true)
}

/// The reasons a command of the core halts with, as its source writes them.
private func haltingReasons() throws -> [String] {
    let runtime = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../../runtime")
    let files = try FileManager.default.contentsOfDirectory(at: runtime, includingPropertiesForKeys: nil)
        .filter { $0.pathExtension == "py" }

    return try files.flatMap { file in
        try String(contentsOf: file, encoding: .utf8).matches(of: /self\.halted = [^"\n]*?"([^"{]+)/).map { String($0.1) }
    }
}

@Test func everyReasonTheCoreHaltsACommandWithIsWrittenForThePerson() throws {
    let reasons = try haltingReasons()

    #expect(reasons.count > 5)
    for reason in reasons { #expect(CoreFailures.known.keys.contains { reason.hasPrefix($0) }, "\(reason)") }
}

@Test func aRequestThatNeedsAModelSaysWhereToConnectOneWhateverTheCoreWrote() throws {
    let line = #"{"v":1,"type":"error","message":"Tam reikia debesies planuotojo","fatal":false,"reason":"needs_model"}"#
    var status = CoreStatus()
    let now = ContinuousClock.now
    status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))), at: now)

    let shown = Message.live(status, strings: english, now: now + .seconds(15))

    #expect(shown == .failure("I need a model for this. Connect one in Settings > Providers."))
    #expect(Message.live(status, strings: english, now: now + .seconds(21)) == nil)
}

@Test @MainActor func thePanelLeadsToTheProvidersPage() {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: english)
    var openings = 0
    guide.showSettings = { openings += 1 }

    guide.openProviders()

    #expect(guide.page == .providers && openings == 1)
}

@Test(arguments: [
    (Account.none, ModelChoice.local), (.auto, .local), (.key, .gateway), (Account("key:some/model"), .gateway),
    (.claude, .other), (Account("anthropic"), .other),
])
func theGuideShowsWhichWayToPlanIsInUse(_ planner: Account, _ choice: ModelChoice) {
    #expect(ModelChoice(planner: planner) == choice)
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
    "Airflow: Settings", "no such file", "GitHub: page not found",
])
func aMessageAlreadyWrittenForThePersonIsLeftAsItIs(_ message: String) {
    #expect(english.coreMessage(message) == message)
    #expect(spanish.coreMessage(message) == message)
}
