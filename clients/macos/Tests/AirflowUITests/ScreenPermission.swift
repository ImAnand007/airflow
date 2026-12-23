import AirflowCore
import AirflowProtocol
import AirflowSetup
@testable import AirflowUI
import Foundation
import Testing

@MainActor private func makeGuide(core screenRecording: String? = nil) throws -> Guide {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: Strings(language: "en"))
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    guard let screenRecording else { return guide }

    let line = #"{"v":1,"type":"permissions","accessibility":"granted","microphone":"granted","#
        + #""screen_recording":"\#(screenRecording)","automation":"granted"}"#
    guide.status.apply(try #require(try CoreMessage.decode(line: Data(line.utf8))))
    return guide
}

@Test @MainActor func theScreenRecordingRowFollowsWhatTheAppReadsUntilTheCoreAnswers() throws {
    let guide = try makeGuide()
    #expect(!guide.isScreenRecordingGranted)

    guide.screenRecording = true
    #expect(guide.isScreenRecordingGranted && !guide.needsReopening)
}

@Test @MainActor func aPermissionGivenAfterTheCoreStartedOffersToOpenAirflowAgain() throws {
    let guide = try makeGuide(core: "denied")
    #expect(!guide.needsReopening)

    guide.screenRecording = true

    #expect(!guide.isScreenRecordingGranted && guide.needsReopening)
}

@Test @MainActor func openingAPaneThatChangesNothingOffersToOpenAirflowAgain() throws {
    let recording = try makeGuide(core: "denied")
    recording.openScreenRecordingSettings()
    #expect(recording.needsReopening)

    let keyboard = try makeGuide(core: "granted")
    keyboard.inputMonitoring = false
    #expect(!keyboard.needsReopening)
    keyboard.request(.inputMonitoring)
    #expect(keyboard.needsReopening)
    keyboard.inputMonitoring = true
    #expect(!keyboard.needsReopening)
}

@Test(arguments: [
    (14, 6, AccessibilityPane.accessibility), (26, 3, .accessibility), (27, 0, .deviceControl), (27, 2, .deviceControl),
    (27, 3, .protectionOverride), (28, 0, .protectionOverride),
])
func theAccessibilityPermissionHasTheNameOfEachRelease(_ major: Int, _ minor: Int, _ pane: AccessibilityPane) {
    #expect(AccessibilityPane(major: major, minor: minor) == pane)
}

@Test func theNewWarningIsExplainedWithTheNameMacOSShows() throws {
    let hint = try #require(AccessibilityPane.protectionOverride.hint)

    for text in [hint.en, hint.es] { #expect(text.contains("System & App Protection Override") && text.contains("+")) }
    #expect(hint.en.contains("all apps") && hint.es.contains("todas las apps"))
    #expect(AccessibilityPane.accessibility.hint == nil)
}

/// macOS 27.3 split the permission in two and kept a pane called Accessibility, which is not the one Airflow uses.
@Test func thePaneThatKeptTheOldNameIsSaidNotToBeTheOne() throws {
    let hint = try #require(AccessibilityPane.protectionOverride.hint)
    let missing = try #require(CoreFailures.kinds["PermissionError"])

    #expect(!hint.en.contains("Accessibility is") && hint.en.contains("The separate Accessibility pane is not the one"))
    #expect(!hint.es.contains("Accesibilidad es") && hint.es.contains("El panel Accesibilidad, que es otro, no sirve"))
    #expect(hint.en.contains("in the list") && hint.en.contains("every time"))
    #expect(hint.es.contains("en la lista") && hint.es.contains("cada vez"))
    #expect(missing.en.contains("System & App Protection Override instead"))
    #expect(missing.es.contains("en su lugar, System & App Protection Override"))
}

@Test @MainActor func aChangeOfScreenRecordingAsksTheCoreAgain() async throws {
    let guide = try makeGuide()
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"en","activation":"hold","#
        + #""hold_key":"fn","cloud":"off","account":"none"},"languages":["en"],"#
        + #""accounts":{"claude":false,"chatgpt":false,"key":false}}"#
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data(ready.utf8))))
    await guide.update(status, session: session)

    guide.screenRecording = true
    await guide.refreshPermissions()

    #expect(try await pipe.sent.compactMap { try ClientMessage.decode(line: $0) } == [.permissionsCheck, .permissionsCheck])
}
