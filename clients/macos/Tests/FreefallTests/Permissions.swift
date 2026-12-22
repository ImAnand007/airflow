import Foundation
import FreefallSetup
import FreefallUI
import Testing

@testable import Freefall

@MainActor private final class FakeAccess: Access {
    var microphoneState: MicrophoneState = .notAsked
    var accessibility = false
    var inputMonitoring = false
    private(set) var requests: [String] = []

    func requestMicrophone() { requests.append("microphone") }
    func requestAccessibility() { requests.append("accessibility") }
    func requestInputMonitoring() { requests.append("inputMonitoring") }
    func openScreenRecording() { requests.append("screenRecording") }
}

@MainActor private func makeGuide() -> Guide {
    Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: Strings(language: "en"))
}

@MainActor @Test func readingInputMonitoringDoesNotPromptUntilTheRowIsUsed() {
    let guide = makeGuide()
    let access = FakeAccess()
    _ = Permissions(guide: guide, access: access)

    #expect(!guide.inputMonitoring)
    #expect(access.requests.isEmpty)

    guide.request(.inputMonitoring)
    #expect(access.requests == ["inputMonitoring"])
    #expect(!guide.granted)
}

@MainActor @Test func grantedInputMonitoringCompletesTheRequiredPermissions() {
    let guide = makeGuide()
    let access = FakeAccess()
    access.microphoneState = .granted
    access.accessibility = true
    access.inputMonitoring = true
    _ = Permissions(guide: guide, access: access)

    #expect(guide.inputMonitoring)
    #expect(guide.granted)
    #expect(!guide.needsWelcome(previouslyShown: true))
    #expect(access.requests.isEmpty)
}

@MainActor @Test func screenRecordingIsAskedForSoTheOpenedPaneListsTheApp() {
    var steps: [String] = []
    let access = SystemAccess(
        openSettings: { steps.append($0.absoluteString) },
        askForScreenRecording: {
            steps.append("asked")
            return false
        })

    access.openScreenRecording()

    #expect(steps == [
        "asked", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    ])
}
