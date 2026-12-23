extension Guide {
    /// What this macOS calls the permission to use other apps and why it warns, while it is missing.
    var accessibilityHint: String? {
        guard !isPermissionGranted(.accessibility) else { return nil }

        return accessibilityPane.hint.map(strings.callAsFunction)
    }

    /// Whether macOS lets Airflow see the screen: the core's answer, or this app's own until the core gives one.
    package var isScreenRecordingGranted: Bool {
        guard let access = status.permissions?.screenRecording, access != .unknown else { return screenRecording }

        return access == .granted
    }

    /// Whether a permission the person went to allow still reads as missing, or was allowed after the core started.
    /// macOS applies those two only when the app opens again.
    package var needsReopening: Bool {
        guard !isScreenRecordingGranted || !isPermissionGranted(.inputMonitoring) else { return false }

        return hasOpenedPermissionPane || (screenRecording && !isScreenRecordingGranted)
    }
}
