import AVFoundation
import ApplicationServices
import CoreGraphics
import AirflowUI
import SwiftUI

// The value of kAXTrustedCheckOptionPrompt; the C global is not concurrency-safe in Swift 6.
private let accessibilityPromptKey = "AXTrustedCheckOptionPrompt"

@MainActor protocol Access {
    var microphoneState: MicrophoneState { get }
    var accessibility: Bool { get }
    var inputMonitoring: Bool { get }
    var screenRecording: Bool { get }
    func requestMicrophone()
    func requestAccessibility()
    func requestInputMonitoring()
    func openScreenRecording()
}

struct SystemAccess: Access {
    let openSettings: (URL) -> Void
    var askForScreenRecording: () -> Bool = CGRequestScreenCaptureAccess
    var microphoneState: MicrophoneState { Self.state(of: AVCaptureDevice.authorizationStatus(for: .audio)) }
    var accessibility: Bool { AXIsProcessTrusted() }
    var inputMonitoring: Bool { CGPreflightListenEventAccess() }
    var screenRecording: Bool { CGPreflightScreenCaptureAccess() }

    func requestMicrophone() {
        switch microphoneAction(for: microphoneState) {
        case .askSystem:
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        case .openSettings:
            openPane("Microphone")
        case .nothing:
            break
        }
    }

    func requestAccessibility() {
        guard accessibilityAction(trusted: accessibility) == .prompt else { return }
        let prompt = [accessibilityPromptKey: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(prompt)
        if !accessibility { openPane("Accessibility") }
    }

    func requestInputMonitoring() {
        guard inputMonitoringAction(granted: inputMonitoring) == .askSystem else { return }
        _ = CGRequestListenEventAccess()
        if !inputMonitoring { openPane("ListenEvent") }
    }

    func openScreenRecording() {
        _ = askForScreenRecording()
        openPane("ScreenCapture")
    }

    private static func state(of status: AVAuthorizationStatus) -> MicrophoneState {
        switch status {
        case .notDetermined: .notAsked
        case .authorized: .granted
        default: .refused
        }
    }

    private func openPane(_ name: String) {
        let address = "x-apple.systempreferences:com.apple.preference.security?Privacy_\(name)"
        if let url = URL(string: address) { openSettings(url) }
    }
}

@MainActor final class Permissions {
    private let guide: Guide
    private let access: any Access
    private var polling: Task<Void, Never>?

    init(guide: Guide, access: any Access) {
        self.guide = guide
        self.access = access
        guide.grantMicrophone = access.requestMicrophone
        guide.grantAccessibility = access.requestAccessibility
        guide.grantInputMonitoring = access.requestInputMonitoring
        guide.grantScreenRecording = access.openScreenRecording
        refresh()
        startPolling()
    }

    /// Keep the four permission states fresh for as long as the app runs.
    func observe() async {
        startPolling()
    }

    private func startPolling() {
        guard polling == nil else { return }
        polling = Task { [weak self] in
            while let self, !Task.isCancelled {
                self.refresh()
                do { try await Task.sleep(for: .seconds(1)) } catch { return }
            }
        }
    }

    private func refresh() {
        let state = access.microphoneState
        let trusted = access.accessibility
        let listening = access.inputMonitoring
        let recording = access.screenRecording
        let needsSettings = state == .refused
        let changed = guide.microphone != (state == .granted) || guide.accessibility != trusted
            || guide.inputMonitoring != listening || guide.screenRecording != recording || guide.microphoneNeedsSettings != needsSettings
        guard changed else { return }

        guide.microphone = state == .granted
        guide.accessibility = trusted
        guide.inputMonitoring = listening
        guide.screenRecording = recording
        guide.microphoneNeedsSettings = needsSettings
        Task { [weak guide] in await guide?.refreshPermissions() }
    }
}
