import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
@testable import FreefallUI
import Testing

@Test func retryClearsThePreviousStartupFailure() throws {
    var status = CoreStatus()
    let bytes = Data(#"{"v":1,"type":"error","message":"Startup failed","fatal":false}"#.utf8)
    status.apply(try #require(try CoreMessage.decode(line: bytes)))
    status.apply(.state(.stopped))
    #expect(status.error != nil)
    status.apply(.state(.loading))
    #expect(status.error == nil)
    #expect(status.errorUntil == nil)
}

@Test @MainActor func startingWithoutAccessReturnsToSetupInsteadOfSendingStart() async throws {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "es"))
    let pipe = MemoryTransport()
    let session = CoreSession(transport: pipe)
    var status = CoreStatus()
    status.apply(.state(.stopped))
    await guide.update(status, session: session)
    var requested = false
    guide.showTour = { requested = true }
    guide.toggle()
    #expect(requested)
    #expect(await pipe.sent.isEmpty)
}

@Test @MainActor func missingPermissionReopensSetupAfterReinstall() {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "es"))
    guide.microphone = true
    guide.accessibility = true
    #expect(guide.needsWelcome(previouslyShown: true))
    guide.inputMonitoring = true
    #expect(!guide.needsWelcome(previouslyShown: true))
    #expect(guide.needsWelcome(previouslyShown: false))
    guide.microphone = false
    #expect(guide.needsWelcome(previouslyShown: true))
}

@Test @MainActor func finishingTheTourCannotSkipRequiredPermissions() {
    let setup = Setup(source: .development, root: URL(filePath: "/unused"))
    let guide = Guide(setup: setup, strings: Strings(language: "es"))
    var finished = false
    guide.finish = { finished = true }
    guide.practice.step = 5
    guide.finishPractice()
    #expect(!finished)
    #expect(guide.practice.step == 0)
    guide.microphone = true
    guide.accessibility = true
    guide.practice.step = 5
    guide.finishPractice()
    #expect(!finished)
    #expect(guide.practice.step == 0)
    guide.inputMonitoring = true
    guide.practice.step = 5
    guide.finishPractice()
    #expect(finished)
}
