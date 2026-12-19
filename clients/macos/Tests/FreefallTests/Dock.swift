import AppKit
import Testing

@testable import Freefall

@Test func aWindowOnScreenPutsTheAppInTheDock() {
    #expect(resolveActivationPolicy(isOnboardingPresent: true, isSettingsPresent: false) == .regular)
    #expect(resolveActivationPolicy(isOnboardingPresent: false, isSettingsPresent: true) == .regular)
    #expect(resolveActivationPolicy(isOnboardingPresent: true, isSettingsPresent: true) == .regular)
}

@Test func noWindowLeavesTheAppInTheMenuBar() {
    #expect(resolveActivationPolicy(isOnboardingPresent: false, isSettingsPresent: false) == .accessory)
}
