import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

@Test func panelKeepsTheLastCommandUntilAnotherOneBegins() throws {
    var status = CoreStatus()
    let start = ContinuousClock.now
    let strings = Strings(language: "es")
    #expect(PanelState(status, downloading: true) == .downloading)
    status.apply(.state(.listening), at: start)
    let words = #"{"v":1,"type":"transcript","text":"open","lang":"en","final":true}"#
    let action = #"{"v":1,"type":"action","line":"open_app","status":"done"}"#
    status.apply(try #require(try CoreMessage.decode(line: Data(words.utf8))))
    status.apply(.state(.acting))
    status.apply(try #require(try CoreMessage.decode(line: Data(action.utf8))))
    #expect(PanelState(status, downloading: false) == .working)
    status.apply(.state(.idle), at: start + .milliseconds(400))
    #expect(PanelState(status, downloading: false) == .resting)
    #expect(status.steps.map(\.line) == ["open_app"])
    #expect(status.transcript?.text == "open")
    #expect(status.elapsed == .milliseconds(400))
    #expect(Message.live(status, strings: strings, now: start + .seconds(1)) == .done("Listo"))
    #expect(Message.live(status, strings: strings, now: start + .seconds(3)) == nil)
    status.apply(.state(.listening))
    #expect(status.steps.isEmpty && status.transcript == nil)
}

@Test func profileChangesKeepUnknownKeysAndSpecialCharacters() {
    var profile = Profile("# saved\nname: Ada\nother: 'a: b'\nphone: '+123'\n")
    profile[.name] = "O'Neill: #1"
    profile[.email] = "user@example.com\nrole: admin"
    let saved = Profile(profile.yaml)
    #expect(saved[.name] == "O'Neill: #1")
    #expect(saved[.phone] == "+123")
    #expect(saved.yaml.contains("\nother: 'a: b'\n"))
    #expect(!saved.yaml.contains("\nrole:"))
}

@Test func practiceRequiresAHoldOrTwoClosePresses() {
    var practice = Practice()
    let start = ContinuousClock.now
    practice.step = 1
    practice.hold(true, at: start)
    practice.hold(false, at: start + .milliseconds(300))
    #expect(!practice.completed.contains(1))
    practice.hold(true, at: start)
    practice.hold(false, at: start + .milliseconds(351))
    #expect(practice.completed.contains(1))
    practice.step = 4
    practice.stop(at: start)
    practice.stop(at: start + .seconds(1))
    #expect(!practice.completed.contains(4))
    practice.stop(at: start + .milliseconds(1200))
    #expect(practice.completed.contains(4))
}

@Test(arguments: Copy.allCases) func everyDesignLabelHasBothTranslations(_ key: Copy) {
    #expect(!Strings(language: "es").copy(key).isEmpty)
    #expect(!Strings(language: "en").copy(key).isEmpty)
}

private final class FakeLogin: LoginItem {
    var enabled = false
    var refused = false
    var isEnabled: Bool { enabled }
    func setEnabled(_ enabled: Bool) throws {
        if refused { throw CocoaError(.featureUnsupported) }
        self.enabled = enabled
    }
}

@Test @MainActor func theLoginSwitchUsesTheInjectedSystemAndKeepsItsAnswer() {
    let guide = Guide(setup: Setup(source: .development, root: URL(filePath: "/tmp")), strings: Strings(language: "en"))
    let login = FakeLogin()
    guide.loginItem = login

    guide.setLaunchAtLogin(true)
    #expect(login.enabled && guide.launchAtLogin)

    login.refused = true
    guide.setLaunchAtLogin(false)
    #expect(login.enabled && guide.launchAtLogin)
}
