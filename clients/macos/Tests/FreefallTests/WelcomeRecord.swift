import Foundation
import FreefallSetup
import FreefallUI
import Testing

@testable import Freefall

private final class FakeFlags: FlagStore {
    private var flags: [String: Bool] = [:]

    func bool(forKey key: String) -> Bool { flags[key] ?? false }
    func set(_ isOn: Bool, forKey key: String) { flags[key] = isOn }
}

@MainActor private func makeGrantedGuide() -> Guide {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/unused")), strings: Strings(language: "en"))
    guide.microphone = true
    guide.accessibility = true
    guide.inputMonitoring = true
    return guide
}

@MainActor @Test func theGuideReturnsAfterMacOSReopensTheAppInTheMiddleOfIt() {
    let flags = FakeFlags()
    var openings = 0

    WelcomeRecord(flags: flags).open(for: makeGrantedGuide()) { openings += 1 }
    WelcomeRecord(flags: flags).open(for: makeGrantedGuide()) { openings += 1 }

    #expect(openings == 2)
}

@MainActor @Test func theGuideStaysAwayOnceThePersonClosedIt() {
    let flags = FakeFlags()
    var openings = 0
    WelcomeRecord(flags: flags).open(for: makeGrantedGuide()) { openings += 1 }

    WelcomeRecord(flags: flags).close()
    WelcomeRecord(flags: flags).open(for: makeGrantedGuide()) { openings += 1 }

    #expect(openings == 1)
}
