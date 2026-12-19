import AppKit

func resolveActivationPolicy(isOnboardingPresent: Bool, isSettingsPresent: Bool) -> NSApplication.ActivationPolicy {
    isOnboardingPresent || isSettingsPresent ? .regular : .accessory
}
