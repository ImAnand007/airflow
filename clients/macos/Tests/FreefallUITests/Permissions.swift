@testable import FreefallUI
import Testing

@Test(arguments: [
    (MicrophoneState.notAsked, PermissionAction.askSystem),
    (MicrophoneState.refused, PermissionAction.openSettings),
    (MicrophoneState.granted, PermissionAction.nothing),
])
func theMicrophoneAsksTheSystemOnlyBeforeTheFirstDecision(
    _ state: MicrophoneState, _ expected: PermissionAction) {
    #expect(microphoneAction(for: state) == expected)
}

@Test(arguments: [
    (true, TrustAction.nothing),
    (false, TrustAction.prompt),
])
func accessibilityAsksTheSystemWhileTheAppIsNotTrusted(_ trusted: Bool, _ expected: TrustAction) {
    #expect(accessibilityAction(trusted: trusted) == expected)
}

@Test(arguments: [
    (false, PermissionAction.askSystem),
    (true, PermissionAction.nothing),
])
func inputMonitoringAsksTheSystemOnlyWhenNotGranted(_ granted: Bool, _ expected: PermissionAction) {
    #expect(inputMonitoringAction(granted: granted) == expected)
}

@Test(arguments: [
    (false, true, true, false, false),
    (true, false, true, false, false),
    (true, true, false, false, false),
    (true, true, true, true, false),
    (true, true, true, false, true),
])
func theCoreStartsAfterSkippingOnlyWithBothPermissionsAndTheSetup(
    _ skipped: Bool, _ granted: Bool, _ setupDone: Bool, _ windowVisible: Bool, _ expected: Bool) {
    #expect(
        shouldStartAfterOnboarding(skipped: skipped, granted: granted, setupDone: setupDone,
                                   windowVisible: windowVisible) == expected)
}
