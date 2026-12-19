import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

private func message(_ record: String) throws -> CoreMessage {
    let line = Data("{\"v\":1,\(record)}".utf8)
    return try #require(try CoreMessage.decode(line: line))
}

private func coreStatus(_ records: [String]) throws -> CoreStatus {
    var status = CoreStatus()
    for record in records {
        status.apply(try message(record))
    }
    return status
}

private func readyStatus() throws -> CoreStatus {
    let root = URL(filePath: #filePath).deletingLastPathComponent().appending(path: "../../../..")
    let bytes = try Data(contentsOf: root.appending(path: "protocol/fixtures/messages.json"))
    let groups = try #require(JSONSerialization.jsonObject(with: bytes) as? [String: [[String: Any]]])
    let ready = try #require(groups["core_to_client"]?.first { $0["type"] as? String == "ready" })
    let line = try JSONSerialization.data(withJSONObject: ready)
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: line)))
    return status
}

private func permissionsLine(
    accessibility: String, microphone: String, automation: String, screenRecording: String = "granted"
) -> String {
    #""type":"permissions","accessibility":"\#(accessibility)","microphone":"\#(microphone)","#
        + #""screen_recording":"\#(screenRecording)","automation":"\#(automation)""#
}

@MainActor private func makeGuide(_ language: String = "en") -> Guide {
    Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: Strings(language: language))
}

@MainActor
@Test func aCoreDenialBlocksGrantedAndOnboardingEvenWhenNativePermissionsPass() async throws {
    let guide = makeGuide()
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = try readyStatus()
    status.apply(try message(permissionsLine(
        accessibility: "denied", microphone: "granted", automation: "granted")))

    await guide.update(status, session: session)

    #expect(!guide.granted)
    #expect(guide.needsWelcome(previouslyShown: true))
    #expect(guide.missingPermissions == [Permission(kind: .accessibility, granted: false, needsSettings: false)])
}

@MainActor
@Test func aCoreDenialPreventsStartingAndFinishingTheTour() async throws {
    let guide = makeGuide()
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = try readyStatus()
    status.apply(try message(permissionsLine(
        accessibility: "granted", microphone: "granted", automation: "denied")))
    await guide.update(status, session: session)

    var requestedTour = false
    guide.showTour = { requestedTour = true }
    guide.toggle()
    #expect(requestedTour)

    var finished = false
    guide.finish = { finished = true }
    guide.practice.step = 5
    guide.finishPractice()
    #expect(!finished)
    #expect(guide.practice.step == 0)

    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(!sent.contains(.start))
}

@MainActor
@Test func aCoreDenialKeepsNativeApprovalsAndDoesNotPollAgain() async throws {
    let guide = makeGuide()
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let ready = try readyStatus()
    await guide.update(ready, session: session)

    var denied = ready
    denied.apply(try message(permissionsLine(
        accessibility: "denied", microphone: "granted", automation: "granted")))
    await guide.update(denied, session: session)
    await guide.refreshPermissions()

    #expect(guide.microphone && guide.accessibility && guide.inputMonitoring)
    #expect(!guide.granted)
    let sent = try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) }
    #expect(sent == [.permissionsCheck])
}

@MainActor
@Test func nativePermissionRequestsStillRunWhileCoreReportsDenial() async throws {
    let guide = makeGuide()
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = try readyStatus()
    status.apply(try message(permissionsLine(
        accessibility: "denied", microphone: "granted", automation: "granted")))
    await guide.update(status, session: session)

    var requested = false
    guide.grantAccessibility = { requested = true }
    guide.request(.accessibility)

    #expect(requested)
}

@MainActor
@Test func deniedAndUnknownMicrophoneKeepTheirActionAndShareRelaunchGuidance() async throws {
    let guide = makeGuide()
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    await guide.update(try readyStatus(), session: session)

    guide.status.apply(try message(permissionsLine(
        accessibility: "granted", microphone: "denied", automation: "granted")))
    let denied = guide.missingPermissions
    let deniedHint = guide.permissionRelaunchHint

    guide.status.apply(try message(permissionsLine(
        accessibility: "granted", microphone: "unknown", automation: "granted")))
    let unasked = guide.missingPermissions
    let unaskedHint = guide.permissionRelaunchHint

    #expect(denied == [Permission(kind: .microphone, granted: false, needsSettings: true)])
    #expect(unasked == [Permission(kind: .microphone, granted: false, needsSettings: false)])
    #expect(!guide.granted)
    #expect(!deniedHint.isEmpty && deniedHint == unaskedHint)
    #expect(deniedHint.contains("reopen"))
    #expect(makeGuide("es-AR").permissionRelaunchHint.contains("volvé"))
}

@Test func menuReportsMissingPermissionsInsteadOfReadyForDeniedAndUnknownCoreState() throws {
    let state = #""type":"state","value":"idle""#
    let denied = try coreStatus([
        state,
        permissionsLine(accessibility: "denied", microphone: "granted", automation: "granted"),
    ])
    let unknown = try coreStatus([
        state,
        permissionsLine(accessibility: "granted", microphone: "unknown", automation: "granted"),
    ])

    let deniedMenu = MenuModel(denied, strings: Strings(language: "en"))
    let unknownMenu = MenuModel(unknown, strings: Strings(language: "en"))

    #expect(deniedMenu.line == "Check permissions")
    #expect(unknownMenu.line == "Check permissions")
    #expect(deniedMenu.symbol == "exclamationmark.triangle")
    #expect(deniedMenu.missing.map(\.permission) == [.accessibility])
    #expect(unknownMenu.requests == [Permission(kind: .microphone, granted: false, needsSettings: false)])
}

@Test func optionalScreenRecordingDenialDoesNotBlockTheMenu() throws {
    let status = try coreStatus([
        #""type":"state","value":"idle""#,
        permissionsLine(
            accessibility: "granted", microphone: "granted", automation: "granted",
            screenRecording: "denied"),
    ])

    let menu = MenuModel(status, strings: Strings(language: "en"))

    #expect(menu.line == "Ready")
    #expect(menu.requests.isEmpty)
}
