import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import Foundation
import Testing

private func finished(_ outcome: String, at now: ContinuousClock.Instant) throws -> CoreStatus {
    var status = CoreStatus()
    status.apply(.state(.acting), at: now)
    let line = Data(#"{"v":1,"type":"action","line":"press","status":"\#(outcome)"}"#.utf8)
    status.apply(try #require(try CoreMessage.decode(line: line)), at: now)
    status.apply(.state(.idle), at: now)
    return status
}

@Test(arguments: ["es", "en"], ["failed", "refused", "skipped"])
func anActionThatDidNotHappenIsExplainedInTheInterfaceLanguage(_ language: String, _ outcome: String) throws {
    let now = ContinuousClock.now
    let strings = Strings(language: language)

    #expect(Message.live(try finished(outcome, at: now), strings: strings, now: now)
        == .failure(strings.copy(.failedAction)))
}

@Test func anActionWithNothingLeftToDoIsNotAFailure() throws {
    let now = ContinuousClock.now
    let strings = Strings(language: "en")
    let status = try finished("noop", at: now)

    #expect(Message.live(status, strings: strings, now: now) == .done(strings.text(.idle)))
    #expect(PanelPlan(status).rows.map(\.kind) == [.done])
}

@Test func aCommandStoppedHalfwayIsShownAsStopped() throws {
    let now = ContinuousClock.now
    let strings = Strings(language: "es")

    #expect(Message.live(try finished("stopped", at: now), strings: strings, now: now)
        == .stopped(strings.text(.stopped)))
}
