import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

private func activationStatus(
    _ activation: Activation = .hold,
    state: CoreState = .stopped
) throws -> CoreStatus {
    let record = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"en","activation":"\#(activation.rawValue)","hold_key":"right_option","cloud":"auto","account":"none"},"languages":["en"],"accounts":{"claude":false,"chatgpt":false,"key":false}}"#
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(record.utf8))))
    status.apply(.state(state))
    return status
}

@Test(arguments: CoreState.allCases)
func activationCanOnlyChangeWhileStopped(_ state: CoreState) throws {
    let status = try activationStatus(state: state)
    let availability = ActivationAvailability(status: status)
    let changes = Changes(\.activation, .wake)
    let expectedAvailability: ActivationAvailability = state == .stopped ? .available : .stopFirst
    let expectedDecision: ActivationDecision = state == .stopped ? .confirm(.wake) : .stopFirst
    let expectedConfirmed: ActivationDecision = state == .stopped ? .apply(changes) : .stopFirst
    let expectedHold: ActivationDecision = state == .stopped
        ? .apply(Changes(\.activation, .hold))
        : .stopFirst

    #expect(availability == expectedAvailability)
    #expect(activationDecision(for: .wake, from: .hold, in: status) == expectedDecision)
    #expect(activationDecision(for: .wake, from: .hold, in: status, isConfirmed: true) == expectedConfirmed)
    #expect(activationDecision(for: .hold, from: .wake, in: status) == expectedHold)
}

@Test func disconnectedCoreRejectsEveryActivationChange() throws {
    let empty = CoreStatus()
    var status = try activationStatus()
    status.apply(.bye)

    #expect(ActivationAvailability(status: empty) == .unavailable)
    #expect(activationDecision(for: .hold, from: .wake, in: empty) == .unavailable)
    #expect(status.settings != nil)
    #expect(ActivationAvailability(status: status) == .unavailable)
    #expect(activationDecision(for: .wake, from: .hold, in: status, isConfirmed: true) == .unavailable)
}

@Test func blockedActivationShowsALocalizedReason() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(english.activationHint(for: .available).isEmpty)
    #expect(english.activationHint(for: .stopFirst) == english.activation(.stopFirst))
    #expect(english.activationHint(for: .stopFirst).localizedCaseInsensitiveContains("stop"))
    #expect(spanish.activationHint(for: .stopFirst).localizedCaseInsensitiveContains("fren"))
    #expect(english.activationHint(for: .unavailable) == english.text(.disconnected))
    #expect(spanish.activationHint(for: .unavailable) == spanish.text(.disconnected))
}

@Test(arguments: [
    (Activation.hold, Activation.wake),
    (Activation.hold, Activation.always),
    (Activation.wake, Activation.always),
    (Activation.always, Activation.wake),
])
func continuousActivationNeedsExplicitConfirmation(_ current: Activation, _ requested: Activation) throws {
    let status = try activationStatus(current)
    let changes = Changes(\.activation, requested)

    #expect(activationDecision(for: requested, from: current, in: status) == .confirm(requested))
    #expect(activationDecision(for: requested, from: current, in: status, isConfirmed: true) == .apply(changes))
    #expect(changes.holdKey == nil)
}

@Test(arguments: [Activation.wake, Activation.always])
func holdIsSelectedImmediately(_ current: Activation) throws {
    let status = try activationStatus(current)

    #expect(activationDecision(for: .hold, from: current, in: status)
        == .apply(Changes(\.activation, .hold)))
}

@Test(arguments: Activation.allCases)
func selectingTheCurrentActivationChangesNothing(_ mode: Activation) throws {
    let status = try activationStatus(mode)

    #expect(activationDecision(for: mode, from: mode, in: status) == .unchanged)
    #expect(activationDecision(for: mode, from: mode, in: status, isConfirmed: true) == .unchanged)
}

@Test func confirmedActivationSendsOnlyTheActivationField() throws {
    let changes = Changes(\.activation, .wake)
    let bytes = try JSONEncoder().encode(changes)
    let fields = try #require(try JSONSerialization.jsonObject(with: bytes) as? [String: Any])

    #expect(fields.keys.sorted() == ["activation"])
    #expect(fields["activation"] as? String == "wake")
}

@Test func continuousWarningsExplainTheMicrophoneInBothLanguages() throws {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let wakeEnglish = try #require(english.activationWarning(for: .wake)).lowercased()
    let wakeSpanish = try #require(spanish.activationWarning(for: .wake)).lowercased()
    let alwaysEnglish = try #require(english.activationWarning(for: .always)).lowercased()
    let alwaysSpanish = try #require(spanish.activationWarning(for: .always)).lowercased()

    #expect(english.activationWarning(for: .hold) == nil)
    #expect(spanish.activationWarning(for: .hold) == nil)
    for word in ["microphone", "open", "wake phrase"] {
        #expect(wakeEnglish.contains(word))
    }
    for word in ["micrófono", "abierto", "frase de activación"] {
        #expect(wakeSpanish.contains(word))
    }
    for word in ["microphone", "stays on", "before", "finish speaking"] {
        #expect(alwaysEnglish.contains(word))
    }
    for word in ["micrófono", "encendido", "antes", "termines"] {
        #expect(alwaysSpanish.contains(word))
    }
}

@Test(arguments: ActivationCopy.allCases)
func activationCopyHasBothLanguages(_ key: ActivationCopy) {
    #expect(!Strings(language: "en").activation(key).isEmpty)
    #expect(!Strings(language: "es-AR").activation(key).isEmpty)
}

@Test(arguments: Activation.allCases)
func confirmationNamesTheSelectedModeInBothLanguages(_ mode: Activation) {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")

    #expect(english.activationConfirmationTitle(for: mode).contains(english.name(mode)))
    #expect(spanish.activationConfirmationTitle(for: mode).contains(spanish.name(mode)))
    #expect(english.activationConfirmationAction(for: mode).contains(english.name(mode)))
    #expect(spanish.activationConfirmationAction(for: mode).contains(spanish.name(mode)))
}

@Test func confirmationCancelIsLocalized() {
    #expect(Strings(language: "en").activation(.cancel) == "Cancel")
    #expect(Strings(language: "es-AR").activation(.cancel) == "Cancelar")
}

@Test @MainActor func activationSelectionUsesTheSettingsFlowOnly() async throws {
    let strings = Strings(language: "en")
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: strings)
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let status = try activationStatus(.wake)
    await guide.update(status, session: session)
    guard case .apply(let changes) = activationDecision(for: .hold, from: .wake, in: status) else {
        Issue.record("hold should apply without confirmation")
        return
    }

    await guide.select(changes)

    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [.settingsSet(Changes(\.activation, .hold))])
    #expect(guide.status.state == .stopped)
}
